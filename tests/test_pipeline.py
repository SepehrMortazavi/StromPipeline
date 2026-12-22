"""The whole pipeline against a real PostgreSQL server, with synthetic data."""

import json
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from strompipeline import pipeline, sample
from strompipeline.config import Settings
from strompipeline.report import write_report
from strompipeline.sources import ContractError
from strompipeline.warehouse import Warehouse
from strompipeline.window import Window

pytestmark = pytest.mark.integration

ROOT = Path(__file__).parent.parent
# The window contains the day on which daylight saving time ends.
WINDOW = Window(date(2026, 10, 24), date(2026, 10, 27))

Query = Callable[[str], Any]


@pytest.fixture
def settings(tmp_path: Path) -> Iterator[Settings]:
    """A fresh database for every test."""
    base = Settings(project_dir=ROOT, landing_uri=str(tmp_path / "landing"))
    name = f"test_{uuid4().hex[:12]}"
    with admin(base) as connection:
        connection.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
    yield base.model_copy(update={"db_name": name})
    with admin(base) as connection:
        connection.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(name)))


def admin(settings: Settings) -> psycopg.Connection:
    return psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        dbname=settings.db_name,
        user=settings.db_user,
        password=settings.db_password.get_secret_value(),
        autocommit=True,
    )


@pytest.fixture
def query(settings: Settings) -> Query:
    def run(statement: str) -> Any:
        with Warehouse.connect(settings) as warehouse:
            return warehouse.connection.execute(statement.encode()).fetchone()

    return run


def test_run_repeat_correct_and_replay(settings: Settings, query: Query, monkeypatch: Any) -> None:
    pipeline.run(settings, WINDOW, use_sample=True)
    hours = 4 * 24 + 1
    assert query("select count(*) from marts.fct_market_hourly") == (hours,)
    assert query("select count(*) from marts.fct_generation_hourly") == (hours * 15,)
    assert query(
        "select hours_with_data from marts.mart_market_daily where date_local = '2026-10-25'"
    ) == (25,)

    # Running the same window again changes nothing.
    pipeline.run(settings, WINDOW, use_sample=True)
    assert query(
        "select sum(rows_inserted), sum(rows_updated) from ops.load_audit"
        " where run_id = (select run_id from ops.pipeline_runs order by started_at desc limit 1)"
    ) == (0, 0)

    # A corrected reading of an old hour reaches the incremental fact table.
    solar = (
        "select generation_mwh from marts.fct_generation_hourly"
        " where production_type = 'solar' and hour_utc = '2026-10-24 10:00+00'"
    )
    before = query(solar)[0]
    original = sample.power_payload

    def corrected(window: Window) -> bytes:
        payload = json.loads(original(window))
        index = payload["unix_seconds"].index(1792836000)
        for series in payload["production_types"]:
            if series["name"] == "Solar":
                series["data"][index] += 400
            if series["name"] == "Residual load":
                series["data"][index] -= 400
        return json.dumps(payload).encode()

    monkeypatch.setattr(sample, "power_payload", corrected)
    pipeline.run(settings, WINDOW, use_sample=True)
    assert query("select max(rows_updated) from ops.load_audit") == (2,)
    assert query(solar)[0] == pytest.approx(before + 100)

    # The landing zone alone is enough to restore the same result.
    expected = query("select sum(generation_mwh) from marts.fct_generation_hourly")[0]
    with Warehouse.connect(settings) as warehouse:
        for schema in ("marts", "intermediate", "staging", "raw", "ops"):
            warehouse.connection.execute(
                sql.SQL("drop schema {} cascade").format(sql.Identifier(schema))
            )
        warehouse.connection.execute("drop table public.schema_migrations")
    assert pipeline.replay(settings) == 9
    assert query("select sum(generation_mwh) from marts.fct_generation_hourly")[0] == pytest.approx(
        expected
    )


def test_failed_quality_check_fails_the_run(
    settings: Settings, query: Query, monkeypatch: Any
) -> None:
    original = sample.price_payload

    def broken(window: Window) -> bytes:
        payload = json.loads(original(window))
        payload["price"][5] = 99999.0
        return json.dumps(payload).encode()

    monkeypatch.setattr(sample, "price_payload", broken)
    with pytest.raises(pipeline.TransformError):
        pipeline.run(settings, WINDOW, use_sample=True)
    assert query("select status, error from ops.pipeline_runs")[0] == "failed"
    # The models behind the failed test are not built, so no report can show the wrong price.
    assert query("select to_regclass('marts.mart_market_daily')") == (None,)


def test_broken_contract_loads_nothing(settings: Settings, query: Query, monkeypatch: Any) -> None:
    monkeypatch.setattr(sample, "power_payload", lambda window: b'{"detail": "maintenance"}')
    with pytest.raises(ContractError):
        pipeline.run(settings, WINDOW, use_sample=True)
    assert query("select count(*) from raw.power_readings") == (0,)
    assert query("select status from ops.pipeline_runs") == ("failed",)


def test_report(settings: Settings, tmp_path: Path) -> None:
    pipeline.run(settings, WINDOW, use_sample=True)
    with Warehouse.connect(settings) as warehouse:
        page = write_report(warehouse, tmp_path / "site", days=30).read_text(encoding="utf-8")
    assert "24.10.2026 to 27.10.2026" in page
    assert "Synthetic sample data" in page
    assert "$" not in page
    assert (tmp_path / "site" / "overview.svg").exists()
