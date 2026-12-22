"""The run: fetch, land, check, load, then build and test the dbt models."""

import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog

from strompipeline import sample
from strompipeline.config import Settings
from strompipeline.http import ApiClient
from strompipeline.landing import Landing, landing_key, open_landing
from strompipeline.sources import Source, all_sources, read_locations
from strompipeline.warehouse import Warehouse
from strompipeline.window import BERLIN, Window

log = structlog.get_logger()

Fetch = Callable[[Source, Window], bytes]


class TransformError(Exception):
    """A dbt command failed, either because of an error or because of a failed data test."""


def dbt(settings: Settings, *arguments: str) -> None:
    command = [
        sys.executable,
        "-c",
        "from dbt.cli.main import cli; cli()",
        *arguments,
        "--project-dir",
        str(settings.dbt_dir),
        "--profiles-dir",
        str(settings.dbt_dir),
    ]
    log.info("dbt started", arguments=" ".join(arguments))
    result = subprocess.run(  # noqa: S603
        command, env={**os.environ, **settings.dbt_env()}, check=False
    )
    if result.returncode != 0:
        raise TransformError(f"dbt {arguments[0]} failed, see the dbt output above")


@contextmanager
def tracked_run(warehouse: Warehouse, command: str, window: Window | None) -> Iterator[UUID]:
    """Record the run in the database, also when it fails."""
    run_id = warehouse.start_run(command, window)
    structlog.contextvars.bind_contextvars(run_id=str(run_id))
    log.info("run started", command=command)
    try:
        yield run_id
    except BaseException as error:
        warehouse.finish_run(run_id, f"{type(error).__name__}: {error}")
        log.error("run failed", error=str(error))
        raise
    else:
        warehouse.finish_run(run_id)
        log.info("run finished")
    finally:
        structlog.contextvars.unbind_contextvars("run_id")


def _load_payload(
    warehouse: Warehouse, run_id: UUID, source: Source, uri: str, payload: bytes
) -> None:
    parsed = source.parse(payload)
    result = warehouse.load(run_id, source.name, uri, source.target, parsed)
    log.info(
        "file loaded",
        source=source.name,
        received=len(parsed.rows),
        missing=parsed.missing,
        inserted=result.inserted,
        updated=result.updated,
    )


def _ingest(
    warehouse: Warehouse,
    landing: Landing,
    sources: list[Source],
    fetch: Fetch,
    *,
    run_id: UUID,
    window: Window,
) -> None:
    for source in sources:
        for chunk in window.chunks(source.chunk_days):
            payload = fetch(source, chunk)
            key = landing_key(source.name, str(chunk.start), str(chunk.end), datetime.now(UTC))
            uri = landing.write(key, payload)
            _load_payload(warehouse, run_id, source, uri, payload)


def _sample_fetch(settings: Settings) -> Fetch:
    locations = len(read_locations(settings.locations_csv))
    generators: dict[str, Callable[[Window], bytes]] = {
        "power": sample.power_payload,
        "price": sample.price_payload,
        "weather": lambda window: sample.weather_payload(window, locations),
    }
    return lambda source, window: generators[source.name](window)


def run(settings: Settings, window: Window, *, use_sample: bool = False) -> None:
    sources = all_sources(settings.locations_csv)
    landing = open_landing(settings.landing_uri)
    recent = window.end >= datetime.now(BERLIN).date() - timedelta(days=1)

    with Warehouse.connect(settings) as warehouse:
        warehouse.migrate(settings.sql_dir)
        with tracked_run(warehouse, "sample" if use_sample else "run", window) as run_id:
            if use_sample:
                _ingest(
                    warehouse,
                    landing,
                    sources,
                    _sample_fetch(settings),
                    run_id=run_id,
                    window=window,
                )
            else:
                with ApiClient(settings.http_timeout_seconds, settings.http_max_attempts) as api:

                    def fetch(source: Source, chunk: Window) -> bytes:
                        request = source.request(chunk)
                        return api.get(request.url, request.params)

                    _ingest(warehouse, landing, sources, fetch, run_id=run_id, window=window)
            if recent:
                dbt(settings, "source", "freshness")
            dbt(settings, "build")


def replay(settings: Settings, source_name: str | None = None) -> int:
    """Load all files of the landing zone again, oldest first, without calling any API."""
    sources = [
        source
        for source in all_sources(settings.locations_csv)
        if source_name in (None, source.name)
    ]
    if not sources:
        raise ValueError(f"unknown source: {source_name}")
    landing = open_landing(settings.landing_uri)

    with Warehouse.connect(settings) as warehouse:
        warehouse.migrate(settings.sql_dir)
        with tracked_run(warehouse, "replay", None) as run_id:
            count = 0
            for source in sources:
                for file in landing.files(source.name):
                    _load_payload(warehouse, run_id, source, file.uri, landing.read(file.key))
                    count += 1
            dbt(settings, "build")
    return count
