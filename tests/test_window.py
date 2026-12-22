from datetime import date, timedelta

import pytest

from strompipeline.window import Window, last_days


def test_last_days_ends_yesterday() -> None:
    assert last_days(3, today=date(2026, 3, 2)) == Window(date(2026, 2, 27), date(2026, 3, 1))


def test_chunks_cover_the_window_without_overlap() -> None:
    chunks = list(Window(date(2026, 1, 1), date(2026, 3, 5)).chunks(31))
    assert chunks == [
        Window(date(2026, 1, 1), date(2026, 1, 31)),
        Window(date(2026, 2, 1), date(2026, 3, 3)),
        Window(date(2026, 3, 4), date(2026, 3, 5)),
    ]


@pytest.mark.parametrize(
    ("day", "hours"), [(date(2026, 3, 29), 23), (date(2026, 10, 25), 25), (date(2026, 7, 1), 24)]
)
def test_length_of_a_local_day(day: date, hours: int) -> None:
    window = Window(day, day)
    assert window.end_utc - window.start_utc == timedelta(hours=hours)


def test_window_must_not_be_reversed() -> None:
    with pytest.raises(ValueError, match="before it starts"):
        Window(date(2026, 1, 2), date(2026, 1, 1))
