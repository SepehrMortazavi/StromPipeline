"""Synthetic payloads with the same structure as the real APIs.

They make it possible to run the whole project without a network connection, for example in the
continuous integration workflow. The numbers are plausible, but they are not measurements.
"""

import json
import math
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from random import Random

from strompipeline.sources import WEATHER_UNITS
from strompipeline.window import BERLIN, Window

QUARTER = 900
HOUR = 3600
YEAR_DAYS = 365.25
WASTE_RENEWABLE = 0.5
SATURDAY = 5


def _times(window: Window) -> list[int]:
    return list(range(int(window.start_utc.timestamp()), int(window.end_utc.timestamp()), QUARTER))


def _noise(second: int, name: str) -> float:
    # A fixed seed per moment and name gives the same value on every run.
    return Random(f"{name}:{second}").uniform(-1, 1)  # noqa: S311


def _wind_factor(second: int) -> float:
    days = second / 86400
    waves = (
        0.45 * math.sin(2 * math.pi * days / 5.3)
        + 0.3 * math.sin(2 * math.pi * days / 2.1 + 1)
        + 0.12 * math.sin(2 * math.pi * days / 0.8 + 2)
    )
    return min(max(0.42 + 0.42 * waves, 0.03), 0.95)


def _solar_factor(second: int) -> float:
    moment = datetime.fromtimestamp(second, UTC)
    season = math.cos(2 * math.pi * (moment.timetuple().tm_yday - 172) / YEAR_DAYS)
    half_day = 6 + 2 * season
    distance = abs(moment.hour + moment.minute / 60 - 11.3)
    if distance >= half_day:
        return 0.0
    clouds = 0.72 + 0.28 * math.sin(2 * math.pi * second / 86400 / 3.7)
    return math.cos(math.pi / 2 * distance / half_day) * (0.45 + 0.33 * season) * clouds


def _load(second: int) -> float:
    local = datetime.fromtimestamp(second, BERLIN)
    hour = local.hour + local.minute / 60
    day_shape = 0.5 - 0.5 * math.cos(2 * math.pi * (hour - 3) / 24)
    weekend = 0.82 if local.weekday() >= SATURDAY else 1.0
    winter = 1 + 0.08 * math.cos(2 * math.pi * local.timetuple().tm_yday / YEAR_DAYS)
    return (43000 + 21000 * day_shape) * weekend * winter + 400 * _noise(second, "load")


def _power(second: int) -> dict[str, float]:
    wind, solar, load = _wind_factor(second), _solar_factor(second), _load(second)
    values = {
        "Hydro Run-of-River": 1500 + 60 * _noise(second, "river"),
        "Biomass": 4400 + 90 * _noise(second, "biomass"),
        "Geothermal": 22.0,
        "Hydro water reservoir": 60.0,
        "Others": 230.0,
        "Waste": 1250.0,
        "Wind offshore": 8500 * min(wind * 1.15, 0.95),
        "Wind onshore": 60000 * wind * 0.8,
        "Solar": 90000 * solar,
    }
    residual = load - values["Wind offshore"] - values["Wind onshore"] - values["Solar"]
    thermal = max(residual - 7500, 2600)
    values |= {
        "Fossil brown coal / lignite": thermal * 0.38,
        "Fossil hard coal": thermal * 0.17,
        "Fossil gas": thermal * 0.4,
        "Fossil oil": thermal * 0.02,
        "Fossil coal-derived gas": thermal * 0.03,
        "Hydro pumped storage": max(residual - 35000, 0) * 0.12,
        "Hydro pumped storage consumption": min(residual - 12000, 0) * 0.15,
    }
    renewable = (
        sum(
            values[name]
            for name in (
                "Hydro Run-of-River",
                "Biomass",
                "Geothermal",
                "Hydro water reservoir",
                "Wind offshore",
                "Wind onshore",
                "Solar",
            )
        )
        + WASTE_RENEWABLE * values["Waste"]
    )
    values |= {
        "Load": load,
        "Residual load": residual,
        "Renewable share of load": 100 * renewable / load,
    }
    return values


def power_payload(window: Window) -> bytes:
    times = _times(window)
    by_time = [_power(second) for second in times]
    series = [
        {"name": name, "data": [round(values[name], 1) for values in by_time]}
        for name in by_time[0]
    ]
    return json.dumps(
        {"unix_seconds": times, "production_types": series, "deprecated": False}
    ).encode()


def price_payload(window: Window) -> bytes:
    times = _times(window)
    prices = []
    for second in times:
        residual = _power(second)["Residual load"] / 1000
        merit_order = 2.1 * residual + 0.0009 * residual**3 - 8
        prices.append(round(merit_order + 4 * _noise(second, "price"), 2))
    return json.dumps(
        {
            "license_info": "synthetic sample data",
            "unix_seconds": times,
            "price": prices,
            "unit": "EUR / MWh",
            "deprecated": False,
        }
    ).encode()


def weather_payload(window: Window, locations: int) -> bytes:
    start = datetime.combine(window.start - timedelta(days=1), datetime.min.time(), UTC)
    hours = ((window.end - window.start).days + 2) * 24
    times = [start + timedelta(hours=hour) for hour in range(hours)]

    def forecast(index: int) -> dict[str, object]:
        def series(value: Callable[[int], float]) -> list[float]:
            return [round(value(int(moment.timestamp()) - index * 1200), 1) for moment in times]

        return {
            "utc_offset_seconds": 0,
            "hourly_units": {"time": "iso8601", **WEATHER_UNITS},
            "hourly": {
                "time": [f"{moment:%Y-%m-%dT%H:%M}" for moment in times],
                "temperature_2m": series(
                    lambda s: (
                        10
                        - 9 * math.cos(2 * math.pi * (s / 86400 % YEAR_DAYS - 15) / YEAR_DAYS)
                        - 3 * math.cos(2 * math.pi * (s % 86400 / 86400 - 0.1))
                    )
                ),
                "wind_speed_100m": series(lambda s: 2.5 + 13 * _wind_factor(s)),
                # The API reports the mean of the preceding hour.
                "shortwave_radiation": series(lambda s: 950 * _solar_factor(s - HOUR // 2)),
            },
        }

    return json.dumps([forecast(index) for index in range(locations)]).encode()
