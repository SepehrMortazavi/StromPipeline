"""The fixtures power.json and price.json are shortened responses of the real API."""

import csv
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from strompipeline import sample
from strompipeline.sources import (
    ContractError,
    EnergyChartsPower,
    EnergyChartsPrice,
    OpenMeteoWeather,
    Source,
    read_locations,
)
from strompipeline.window import Window

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
SEEDS = ROOT / "transform" / "seeds"
DAY = Window(date(2026, 12, 1), date(2026, 12, 1))
LOCATIONS = read_locations(SEEDS / "weather_locations.csv")


def load(name: str) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return payload


def weather() -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = json.loads(sample.weather_payload(DAY, len(LOCATIONS)))
    return payload


def test_power_becomes_one_row_per_series_and_time() -> None:
    parsed = EnergyChartsPower().parse((FIXTURES / "power.json").read_bytes())
    assert len(parsed.rows) == 21 * 3
    # Midnight in Germany is 23:00 UTC on the day before.
    midnight = datetime(2026, 11, 30, 23, tzinfo=UTC)
    assert ("Wind offshore", midnight, 5256.4) in parsed.rows


def test_every_published_series_is_classified() -> None:
    with (SEEDS / "production_types.csv").open(encoding="utf-8") as file:
        known = {row["series_name"] for row in csv.DictReader(file)}
    assert {series["name"] for series in load("power.json")["production_types"]} <= known


def test_classification_reproduces_the_published_renewable_share() -> None:
    with (SEEDS / "production_types.csv").open(encoding="utf-8") as file:
        fraction = {
            row["series_name"]: float(row["renewable_fraction"] or 0)
            for row in csv.DictReader(file)
        }
    series = {item["name"]: item["data"] for item in load("power.json")["production_types"]}
    for index, published in enumerate(series["Renewable share of load"]):
        renewable = sum(values[index] * fraction[name] for name, values in series.items())
        assert 100 * renewable / series["Load"][index] == pytest.approx(published, abs=0.06)


def test_price_rows() -> None:
    parsed = EnergyChartsPrice().parse((FIXTURES / "price.json").read_bytes())
    assert parsed.rows[0] == ("DE-LU", datetime(2026, 11, 30, 23, tzinfo=UTC), 186.51)
    assert parsed.missing == 0


def test_missing_values_are_counted_and_not_loaded() -> None:
    payload = load("price.json")
    payload["price"][2] = None
    parsed = EnergyChartsPrice().parse(json.dumps(payload).encode())
    assert (len(parsed.rows), parsed.missing) == (4, 1)


def test_weather_rows_are_in_utc() -> None:
    parsed = OpenMeteoWeather(LOCATIONS).parse(json.dumps(weather()).encode())
    assert len(parsed.rows) == len(LOCATIONS) * 48
    assert parsed.rows[0][:2] == (LOCATIONS[0].location_id, datetime(2026, 11, 30, tzinfo=UTC))


def test_weather_request_covers_the_whole_local_day() -> None:
    params = OpenMeteoWeather(LOCATIONS).request(DAY).params
    assert (params["start_date"], params["end_date"]) == ("2026-11-30", "2026-12-01")
    assert len(params["latitude"].split(",")) == len(LOCATIONS)


def _shorter_series(payload: Any) -> None:
    payload["production_types"][3]["data"].pop()


def _repeated_time(payload: Any) -> None:
    payload["unix_seconds"][1] = payload["unix_seconds"][0]


def _repeated_series(payload: Any) -> None:
    payload["production_types"].append(payload["production_types"][0])


def _text_value(payload: Any) -> None:
    payload["production_types"][0]["data"][0] = "n/a"


def _other_currency(payload: Any) -> None:
    payload["unit"] = "GBP / MWh"


def _wrong_wind_unit(payload: Any) -> None:
    payload[0]["hourly_units"]["wind_speed_100m"] = "km/h"


def _location_missing(payload: Any) -> None:
    payload.pop()


@pytest.mark.parametrize(
    ("source", "payload", "damage", "message"),
    [
        (EnergyChartsPower(), load("power.json"), _shorter_series, "number of timestamps"),
        (EnergyChartsPower(), load("power.json"), _repeated_time, "strictly increasing"),
        (EnergyChartsPower(), load("power.json"), _repeated_series, "occurs twice"),
        (EnergyChartsPower(), load("power.json"), _text_value, "valid number"),
        (EnergyChartsPrice(), load("price.json"), _other_currency, "unexpected price unit"),
        (OpenMeteoWeather(LOCATIONS), weather(), _wrong_wind_unit, "unexpected unit"),
        (OpenMeteoWeather(LOCATIONS), weather(), _location_missing, "locations"),
    ],
)
def test_broken_payloads_are_rejected(
    source: Source, payload: Any, damage: Any, message: str
) -> None:
    damage(payload)
    with pytest.raises(ContractError, match=message):
        source.parse(json.dumps(payload).encode())


def test_an_error_page_is_rejected() -> None:
    with pytest.raises(ContractError):
        EnergyChartsPower().parse(b"<html>maintenance</html>")
