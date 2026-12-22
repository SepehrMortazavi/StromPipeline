"""The three data sources: how to request each one and how to turn its payload into rows.

Every payload is checked against a strict contract first. A response that does not match the
contract stops the run before anything reaches the database.
"""

import csv
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Protocol, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from strompipeline.window import Window

Row = tuple[Any, ...]


class ContractError(Exception):
    """The payload does not have the agreed structure."""


@dataclass(frozen=True)
class Parsed:
    rows: list[Row]
    missing: int


@dataclass(frozen=True)
class Target:
    """Where the rows of a source are stored."""

    table: str
    keys: tuple[str, ...]
    values: tuple[str, ...]


@dataclass(frozen=True)
class Request:
    url: str
    params: Mapping[str, str]


class Source(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def target(self) -> Target: ...
    @property
    def chunk_days(self) -> int: ...

    def request(self, window: Window) -> Request: ...
    def parse(self, payload: bytes) -> Parsed: ...


class _Contract(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)


def _check_timeline(times: list[Any]) -> None:
    if not times:
        raise ValueError("the payload contains no timestamps")
    if any(later <= earlier for earlier, later in pairwise(times)):
        raise ValueError("timestamps are not strictly increasing")


def _parse_contract[T](adapter: TypeAdapter[T], payload: bytes, source: str) -> T:
    try:
        return adapter.validate_json(payload)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "payload"
        raise ContractError(f"{source}: {where}: {first['msg']}") from error


class _Series(_Contract):
    name: str = Field(min_length=1)
    data: list[float | None]


class _PowerPayload(_Contract):
    unix_seconds: list[int]
    production_types: list[_Series] = Field(min_length=1)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        _check_timeline(self.unix_seconds)
        names = [series.name for series in self.production_types]
        if len(set(names)) != len(names):
            raise ValueError("a series name occurs twice")
        for series in self.production_types:
            if len(series.data) != len(self.unix_seconds):
                raise ValueError(f"series {series.name!r} does not match the number of timestamps")
        return self


class EnergyChartsPower:
    name = "power"
    chunk_days = 31
    target = Target("raw.power_readings", ("series_name", "measured_at"), ("value",))
    _adapter = TypeAdapter(_PowerPayload)

    def request(self, window: Window) -> Request:
        return Request(
            "https://api.energy-charts.info/public_power",
            {"country": "de", "start": str(window.start), "end": str(window.end)},
        )

    def parse(self, payload: bytes) -> Parsed:
        data = _parse_contract(self._adapter, payload, self.name)
        times = [datetime.fromtimestamp(second, UTC) for second in data.unix_seconds]
        rows: list[Row] = [
            (series.name, measured_at, value)
            for series in data.production_types
            for measured_at, value in zip(times, series.data, strict=True)
            if value is not None
        ]
        return Parsed(rows, len(times) * len(data.production_types) - len(rows))


class _PricePayload(_Contract):
    unix_seconds: list[int]
    price: list[float | None]
    unit: str

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        _check_timeline(self.unix_seconds)
        if len(self.price) != len(self.unix_seconds):
            raise ValueError("the number of prices does not match the number of timestamps")
        if self.unit.replace(" ", "") != "EUR/MWh":
            raise ValueError(f"unexpected price unit {self.unit!r}")
        return self


class EnergyChartsPrice:
    name = "price"
    chunk_days = 31
    target = Target("raw.price_readings", ("bidding_zone", "measured_at"), ("price_eur_mwh",))
    bidding_zone = "DE-LU"
    _adapter = TypeAdapter(_PricePayload)

    def request(self, window: Window) -> Request:
        return Request(
            "https://api.energy-charts.info/price",
            {"bzn": self.bidding_zone, "start": str(window.start), "end": str(window.end)},
        )

    def parse(self, payload: bytes) -> Parsed:
        data = _parse_contract(self._adapter, payload, self.name)
        rows: list[Row] = [
            (self.bidding_zone, datetime.fromtimestamp(second, UTC), price)
            for second, price in zip(data.unix_seconds, data.price, strict=True)
            if price is not None
        ]
        return Parsed(rows, len(data.price) - len(rows))


def _utc_if_naive(value: Any) -> Any:
    """Open-Meteo sends UTC times without an offset, for example 2026-12-01T00:00."""
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return value


UtcTime = Annotated[AwareDatetime, BeforeValidator(_utc_if_naive)]

# An unexpected unit must stop the load, because a silent switch to km/h would corrupt the data.
WEATHER_UNITS = {
    "temperature_2m": "°C",
    "wind_speed_100m": "m/s",
    "shortwave_radiation": "W/m²",
}


class _Hourly(_Contract):
    time: list[UtcTime]
    temperature_2m: list[float | None]
    wind_speed_100m: list[float | None]
    shortwave_radiation: list[float | None]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        _check_timeline(self.time)
        for name in WEATHER_UNITS:
            if len(getattr(self, name)) != len(self.time):
                raise ValueError(f"variable {name!r} does not match the number of timestamps")
        return self


class _WeatherPayload(_Contract):
    utc_offset_seconds: int
    hourly_units: dict[str, str]
    hourly: _Hourly

    @model_validator(mode="after")
    def _expected_units(self) -> Self:
        if self.utc_offset_seconds != 0:
            raise ValueError("times are not in UTC")
        for name, unit in WEATHER_UNITS.items():
            if self.hourly_units.get(name) != unit:
                raise ValueError(f"unexpected unit {self.hourly_units.get(name)!r} for {name!r}")
        return self


@dataclass(frozen=True)
class Location:
    location_id: str
    latitude: str
    longitude: str


def read_locations(path: Path) -> list[Location]:
    with path.open(encoding="utf-8", newline="") as file:
        return [
            Location(row["location_id"], row["latitude"], row["longitude"])
            for row in csv.DictReader(file)
        ]


class OpenMeteoWeather:
    name = "weather"
    chunk_days = 31
    target = Target(
        "raw.weather_readings",
        ("location_id", "measured_at"),
        ("temperature_c", "wind_speed_ms", "radiation_wm2"),
    )
    _adapter = TypeAdapter(list[_WeatherPayload])

    def __init__(self, locations: list[Location]) -> None:
        self._locations = locations

    def request(self, window: Window) -> Request:
        # A local day starts on the previous day in UTC. One extra UTC day is not needed at the
        # end, because midnight in Germany is always before midnight in UTC.
        return Request(
            "https://historical-forecast-api.open-meteo.com/v1/forecast",
            {
                "latitude": ",".join(location.latitude for location in self._locations),
                "longitude": ",".join(location.longitude for location in self._locations),
                "start_date": str(window.start - timedelta(days=1)),
                "end_date": str(window.end),
                "hourly": ",".join(WEATHER_UNITS),
                "wind_speed_unit": "ms",
                "timezone": "UTC",
            },
        )

    def parse(self, payload: bytes) -> Parsed:
        data = _parse_contract(self._adapter, payload, self.name)
        if len(data) != len(self._locations):
            raise ContractError(
                f"{self.name}: expected {len(self._locations)} locations, received {len(data)}"
            )
        rows: list[Row] = []
        missing = 0
        for location, forecast in zip(self._locations, data, strict=True):
            hourly = forecast.hourly
            for measured_at, *values in zip(
                hourly.time,
                hourly.temperature_2m,
                hourly.wind_speed_100m,
                hourly.shortwave_radiation,
                strict=True,
            ):
                if all(value is None for value in values):
                    missing += 1
                else:
                    rows.append((location.location_id, measured_at, *values))
        return Parsed(rows, missing)


def all_sources(locations_csv: Path) -> list[Source]:
    return [
        EnergyChartsPower(),
        EnergyChartsPrice(),
        OpenMeteoWeather(read_locations(locations_csv)),
    ]
