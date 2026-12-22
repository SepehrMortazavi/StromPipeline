"""A static HTML report built from the mart tables, with charts drawn as inline SVG."""

import json
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime
from html import escape
from pathlib import Path
from string import Template
from typing import LiteralString

from psycopg.rows import class_row

from strompipeline.warehouse import Warehouse

WIDTH, HEIGHT = 860, 300
LEFT, RIGHT, TOP, BOTTOM = 48, 64, 14, 26
MAX_BAR_WIDTH = 24
STACK = (("wind", "Wind"), ("solar", "Solar"), ("other", "Other sources"), ("fossil", "Fossil"))
TECHNOLOGIES = (
    ("solar", "Solar"),
    ("wind_onshore", "Wind onshore"),
    ("wind_offshore", "Wind offshore"),
)
LIGHT = {
    "surface": "#ffffff",
    "text": "#191919",
    "muted": "#666666",
    "grid": "#e6e6e6",
    "wind": "#257de0",
    "solar": "#f47230",
    "other": "#00b894",
    "fossil": "#f2a600",
}
DARK = {
    "surface": "#191919",
    "text": "#efefef",
    "muted": "#9c9c9c",
    "grid": "#333333",
    "wind": "#338ced",
    "solar": "#e76624",
    "other": "#00a888",
    "fossil": "#d28e05",
}


@dataclass(frozen=True)
class Day:
    date_local: date
    price_mean: float
    price_min: float
    price_max: float
    negative_hours: int
    load: float
    renewable_share: float
    wind: float
    solar: float
    other: float
    fossil: float


@dataclass(frozen=True)
class Capture:
    month_local: date
    production_type: str
    capture_price: float
    capture_rate: float | None


DAYS_SQL: LiteralString = """
    select date_local, price_mean_eur_mwh as price_mean, price_min_eur_mwh as price_min,
        price_max_eur_mwh as price_max, negative_price_hours as negative_hours,
        load_gwh as load, renewable_share_of_load as renewable_share,
        wind_gwh as wind, solar_gwh as solar, fossil_gwh as fossil,
        generation_gwh - wind_gwh - solar_gwh - fossil_gwh as other
    from marts.mart_market_daily
    where price_mean_eur_mwh is not null
        and date_local > (select max(date_local) from marts.mart_market_daily) - %s::int
    order by date_local
"""
CAPTURE_SQL: LiteralString = """
    select month_local, production_type, capture_price_eur_mwh as capture_price, capture_rate
    from marts.mart_capture_monthly
    where production_type in ('solar', 'wind_onshore', 'wind_offshore')
        and capture_price_eur_mwh is not null
    order by month_local desc
    limit 18
"""


def _day_name(day: date) -> str:
    return f"{day.day} {day:%b}"


def _ticks(low: float, high: float, count: int = 5) -> list[float]:
    """Round axis values that cover the range from low to high."""
    raw = (high - low) / count or 1
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)
    first, last = math.floor(low / step), math.ceil(high / step)
    return [step * index for index in range(first, last + 1)]


class _Plot:
    """Maps values to positions and draws the axes."""

    def __init__(self, days: list[Day], low: float, high: float, colors: dict[str, str]) -> None:
        self.colors = colors
        self.ticks = _ticks(low, high)
        self.band = (WIDTH - LEFT - RIGHT) / len(days)
        self._days = days

    def x(self, index: int) -> float:
        return LEFT + (index + 0.5) * self.band

    def y(self, value: float) -> float:
        low, high = self.ticks[0], self.ticks[-1]
        return TOP + (high - value) / (high - low) * (HEIGHT - TOP - BOTTOM)

    def axes(self) -> str:
        parts = []
        for tick in self.ticks:
            y = self.y(tick)
            color = self.colors["muted"] if tick == 0 else self.colors["grid"]
            parts.append(
                f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y:.1f}" y2="{y:.1f}" '
                f'stroke="{color}"/>'
                f'<text x="{LEFT - 8}" y="{y + 4:.1f}" text-anchor="end" '
                f'fill="{self.colors["muted"]}">{tick:,.0f}</text>'
            )
        every = math.ceil(len(self._days) / 10)
        parts += [
            f'<text x="{self.x(index):.1f}" y="{HEIGHT - 6}" text-anchor="middle" '
            f'fill="{self.colors["muted"]}">{_day_name(day.date_local)}</text>'
            for index, day in enumerate(self._days)
            if index % every == 0
        ]
        return "".join(parts)


def price_chart(days: list[Day], colors: dict[str, str]) -> str:
    plot = _Plot(
        days, min(0, *(day.price_min for day in days)), max(day.price_max for day in days), colors
    )
    top = [f"{plot.x(i):.1f},{plot.y(day.price_max):.1f}" for i, day in enumerate(days)]
    low = [f"{plot.x(i):.1f},{plot.y(day.price_min):.1f}" for i, day in enumerate(days)]
    mean = [f"{plot.x(i):.1f},{plot.y(day.price_mean):.1f}" for i, day in enumerate(days)]
    end_x, end_y = plot.x(len(days) - 1), plot.y(days[-1].price_mean)
    return (
        f"{plot.axes()}"
        f'<polygon points="{" ".join(top + low[::-1])}" fill="{colors["wind"]}" opacity="0.12"/>'
        f'<polyline points="{" ".join(mean)}" fill="none" stroke="{colors["wind"]}" '
        f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
        f'<circle cx="{end_x:.1f}" cy="{end_y:.1f}" r="4.5" fill="{colors["wind"]}" '
        f'stroke="{colors["surface"]}" stroke-width="2"/>'
        f'<text x="{end_x + 10:.1f}" y="{end_y + 4:.1f}" fill="{colors["text"]}" '
        f'font-weight="600">{days[-1].price_mean:.0f}</text>'
    )


def mix_chart(days: list[Day], colors: dict[str, str]) -> str:
    totals = [sum(max(getattr(day, key), 0) for key, _ in STACK) for day in days]
    plot = _Plot(days, 0, max(totals), colors)
    width = min(plot.band - 2, MAX_BAR_WIDTH)
    parts = [plot.axes()]
    for index, day in enumerate(days):
        base = 0.0
        x = plot.x(index) - width / 2
        for key, _ in STACK:
            value = max(getattr(day, key), 0)
            bottom, top = plot.y(base), plot.y(base + value)
            base += value
            # The gap of two pixels separates neighbouring segments without a border.
            height = bottom - top - (2 if key != STACK[-1][0] else 0)
            if height > 0:
                parts.append(
                    f'<rect x="{x:.1f}" y="{bottom - height:.1f}" width="{width:.1f}" '
                    f'height="{height:.1f}" fill="{colors[key]}"/>'
                )
    return "".join(parts)


def _hover_targets(days: list[Day], details: list[str]) -> str:
    band = (WIDTH - LEFT - RIGHT) / len(days)
    return "".join(
        f'<rect class="hit" tabindex="0" x="{LEFT + index * band:.1f}" y="{TOP}" '
        f'width="{band:.1f}" height="{HEIGHT - TOP - BOTTOM}" fill="transparent" '
        f'data-tip="{escape(json.dumps([_day_name(day.date_local), detail]))}"/>'
        for index, (day, detail) in enumerate(zip(days, details, strict=True))
    )


def overview_svg(days: list[Day], note: str) -> str:
    """Both charts in one image with fixed colors, for use in documents."""
    colors = LIGHT
    legend, x = "", LEFT
    for key, label in STACK:
        legend += (
            f'<rect x="{x}" y="414" width="10" height="10" rx="2" fill="{colors[key]}"/>'
            f'<text x="{x + 16}" y="423" fill="{colors["muted"]}">{label}</text>'
        )
        x += 34 + 7 * len(label)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} 760" '
        f'font-family="system-ui, sans-serif" font-size="12">'
        f'<rect width="{WIDTH}" height="760" fill="{colors["surface"]}"/>'
        f'<g fill="{colors["text"]}" font-size="15" font-weight="600">'
        f'<text x="{LEFT}" y="28">Day ahead price, EUR per MWh</text>'
        f'<text x="{LEFT}" y="398">Daily generation, GWh</text></g>'
        f'<text x="{LEFT}" y="46" fill="{colors["muted"]}">'
        "Line: daily mean. Area: lowest to highest hour.</text>"
        f'<g transform="translate(0 52)">{price_chart(days, colors)}</g>{legend}'
        f'<g transform="translate(0 428)">{mix_chart(days, colors)}</g>'
        f'<text x="{LEFT}" y="750" fill="{colors["muted"]}">{escape(note)}</text></svg>\n'
    )


def _capture_table(rows: list[Capture]) -> str:
    months = sorted({row.month_local for row in rows}, reverse=True)
    cells = {(row.month_local, row.production_type): row for row in rows}
    head = "".join(f"<th>{label}</th>" for _, label in TECHNOLOGIES)
    body = ""
    for month in months:
        body += f"<tr><th>{month:%B %Y}</th>"
        for key, _ in TECHNOLOGIES:
            cell = cells.get((month, key))
            rate = "" if cell is None or cell.capture_rate is None else f"{cell.capture_rate:.0%}"
            price = "" if cell is None else f"{cell.capture_price:.0f} EUR"
            body += f"<td><b>{rate}</b> <small>{price}</small></td>"
        body += "</tr>"
    return f"<table><thead><tr><th>Month</th>{head}</tr></thead><tbody>{body}</tbody></table>"


def _day_table(days: list[Day]) -> str:
    head = "".join(
        f"<th>{name}</th>"
        for name in (
            "Day",
            "Mean price",
            "Lowest",
            "Highest",
            "Hours below zero",
            "Renewable share",
            "Wind GWh",
            "Solar GWh",
            "Other GWh",
            "Fossil GWh",
        )
    )
    body = "".join(
        f"<tr><th>{day.date_local:%d.%m.%Y}</th><td>{day.price_mean:.1f}</td>"
        f"<td>{day.price_min:.1f}</td><td>{day.price_max:.1f}</td><td>{day.negative_hours}</td>"
        f"<td>{day.renewable_share:.0%}</td><td>{day.wind:.0f}</td><td>{day.solar:.0f}</td>"
        f"<td>{day.other:.0f}</td><td>{day.fossil:.0f}</td></tr>"
        for day in reversed(days)
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _tiles(days: list[Day]) -> str:
    load = sum(day.load for day in days)
    share = sum(day.renewable_share * day.load for day in days) / load
    highest = max(days, key=lambda day: day.price_max)
    values = (
        ("Mean price", f"{sum(day.price_mean for day in days) / len(days):.0f}", "EUR per MWh"),
        ("Renewable share of load", f"{share:.0%}", "weighted by load"),
        ("Hours below zero", f"{sum(day.negative_hours for day in days)}", "negative prices"),
        ("Highest hour", f"{highest.price_max:.0f}", f"EUR, {_day_name(highest.date_local)}"),
    )
    return "".join(
        f"<div><span>{label}</span><strong>{value}</strong><small>{unit}</small></div>"
        for label, value, unit in values
    )


def _css_variables(colors: dict[str, str]) -> str:
    return "".join(f"--{name}:{value};" for name, value in colors.items())


def write_report(warehouse: Warehouse, out: Path, days: int) -> Path:
    connection = warehouse.connection
    with connection.cursor(row_factory=class_row(Day)) as cursor:
        daily = cursor.execute(DAYS_SQL, (days,)).fetchall()
    with connection.cursor(row_factory=class_row(Capture)) as cursor:
        capture = cursor.execute(CAPTURE_SQL).fetchall()
    if not daily:
        raise ValueError("the mart tables contain no days, run the pipeline first")
    row = connection.execute(
        "select exists (select from ops.pipeline_runs where command = 'sample')"
    ).fetchone()
    synthetic = bool(row and row[0])

    note = (
        "Synthetic sample data, not measurements."
        if synthetic
        else "Data: Energy-Charts.info and Bundesnetzagentur | SMARD.de, CC BY 4.0."
    )
    variables = {name: f"var(--{name})" for name in LIGHT}
    price_tips = [
        f"{day.price_mean:.1f} EUR mean, {day.price_min:.1f} to {day.price_max:.1f}"
        for day in daily
    ]
    mix_tips = [
        ", ".join(f"{label} {getattr(day, key):.0f}" for key, label in STACK) + " GWh"
        for day in daily
    ]
    page = Template((Path(__file__).parent / "report.html").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    path = out / "index.html"
    path.write_text(
        page.substitute(
            light=_css_variables(LIGHT),
            dark=_css_variables(DARK),
            view=f"0 0 {WIDTH} {HEIGHT}",
            period=f"{daily[0].date_local:%d.%m.%Y} to {daily[-1].date_local:%d.%m.%Y}",
            created=f"{datetime.now(UTC):%d.%m.%Y %H:%M} UTC",
            banner=f'<p class="banner">{note}</p>' if synthetic else "",
            tiles=_tiles(daily),
            price=price_chart(daily, variables) + _hover_targets(daily, price_tips),
            mix=mix_chart(daily, variables) + _hover_targets(daily, mix_tips),
            legend="".join(
                f'<span><i style="background:var(--{key})"></i>{label}</span>'
                for key, label in STACK
            ),
            capture=_capture_table(capture),
            table=_day_table(daily),
        ),
        encoding="utf-8",
    )
    (out / "overview.svg").write_text(overview_svg(daily, note), encoding="utf-8")
    return path
