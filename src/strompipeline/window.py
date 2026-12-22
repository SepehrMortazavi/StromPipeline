"""Date windows. A day always means a calendar day in German local time."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")


@dataclass(frozen=True)
class Window:
    """An inclusive range of local days."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError(f"window ends ({self.end}) before it starts ({self.start})")

    def chunks(self, days: int) -> Iterator["Window"]:
        """Split the window so that a long backfill becomes several small requests."""
        start = self.start
        while start <= self.end:
            end = min(start + timedelta(days=days - 1), self.end)
            yield Window(start, end)
            start = end + timedelta(days=1)

    @property
    def start_utc(self) -> datetime:
        return datetime.combine(self.start, time.min, BERLIN).astimezone(UTC)

    @property
    def end_utc(self) -> datetime:
        """The first moment after the window."""
        return datetime.combine(self.end + timedelta(days=1), time.min, BERLIN).astimezone(UTC)


def last_days(days: int, today: date | None = None) -> Window:
    """The most recent complete days, ending yesterday."""
    yesterday = (today or datetime.now(BERLIN).date()) - timedelta(days=1)
    return Window(yesterday - timedelta(days=days - 1), yesterday)
