"""Command line interface."""

import logging
from datetime import datetime
from pathlib import Path
from typing import Annotated

import structlog
import typer

from strompipeline import pipeline
from strompipeline.config import Settings
from strompipeline.report import write_report
from strompipeline.warehouse import Warehouse
from strompipeline.window import Window, last_days

app = typer.Typer(
    help="Data pipeline for the German electricity market.",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)

Day = Annotated[datetime | None, typer.Option(formats=["%Y-%m-%d"])]


@app.callback()
def configure(
    json_logs: Annotated[
        bool, typer.Option(envvar="STROM_JSON_LOGS", help="Write logs as JSON lines.")
    ] = False,
) -> None:
    renderer: structlog.typing.Processor = (
        structlog.processors.JSONRenderer() if json_logs else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
    )


@app.command()
def run(
    start: Day = None,
    end: Day = None,
    days: Annotated[
        int, typer.Option(min=1, help="Number of complete days to load if no start is given.")
    ] = 3,
    sample: Annotated[
        bool, typer.Option(help="Use synthetic data instead of the public APIs.")
    ] = False,
) -> None:
    """Load a date window, then build and test all models."""
    if (start is None) != (end is None):
        raise typer.BadParameter("give both a start and an end, or neither of them")
    window = Window(start.date(), end.date()) if start and end else last_days(days)
    pipeline.run(Settings(), window, use_sample=sample)


@app.command()
def replay(
    source: Annotated[str | None, typer.Option(help="power, price or weather")] = None,
) -> None:
    """Rebuild the database from the landing zone without calling any API."""
    count = pipeline.replay(Settings(), source)
    typer.echo(f"{count} files loaded")


@app.command()
def migrate() -> None:
    """Create or update the raw tables."""
    settings = Settings()
    with Warehouse.connect(settings) as warehouse:
        applied = warehouse.migrate(settings.sql_dir)
    typer.echo(f"applied: {', '.join(applied) or 'nothing, the database is up to date'}")


@app.command()
def report(
    out: Annotated[Path, typer.Option(help="Folder for the HTML page.")] = Path("site"),
    days: Annotated[int, typer.Option(min=2, max=92, help="Number of days to show.")] = 30,
) -> None:
    """Write a static HTML report from the mart tables."""
    settings = Settings()
    with Warehouse.connect(settings) as warehouse:
        path = write_report(warehouse, out, days)
    typer.echo(f"written: {path}")


if __name__ == "__main__":
    app()
