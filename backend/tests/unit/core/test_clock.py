from datetime import UTC, date, datetime, timedelta

import pytest

from swing_edge.core.clock import (
    IST,
    FixedClock,
    SystemClock,
    is_after_close,
    market_date,
    to_ist,
)
from swing_edge.core.errors import NaiveDatetimeError


def test_market_date_rolls_over_at_ist_midnight() -> None:
    # 18:29 UTC = 23:59 IST same day; 18:30 UTC = 00:00 IST next day
    assert market_date(datetime(2026, 12, 11, 18, 29, tzinfo=UTC)) == date(2026, 12, 11)
    assert market_date(datetime(2026, 12, 11, 18, 30, tzinfo=UTC)) == date(2026, 12, 12)


def test_to_ist_keeps_instant() -> None:
    utc = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    ist = to_ist(utc)
    assert ist == utc
    assert ist.tzinfo == IST
    assert ist.hour == 15
    assert ist.minute == 30


def test_is_after_close() -> None:
    assert not is_after_close(datetime(2026, 12, 11, 9, 59, tzinfo=UTC))  # 15:29 IST
    assert is_after_close(datetime(2026, 12, 11, 10, 0, tzinfo=UTC))  # 15:30 IST


def test_naive_datetime_rejected() -> None:
    naive = datetime(2026, 12, 11, 10, 0)  # noqa: DTZ001 - testing the guard
    with pytest.raises(NaiveDatetimeError):
        market_date(naive)
    with pytest.raises(NaiveDatetimeError):
        FixedClock(naive)


def test_fixed_clock_is_utc_and_advances() -> None:
    clock = FixedClock(datetime(2026, 12, 11, 16, 0, tzinfo=IST))
    assert clock.now() == datetime(2026, 12, 11, 10, 30, tzinfo=UTC)
    assert clock.now().tzinfo == UTC
    clock.advance(timedelta(days=1))
    assert market_date(clock.now()) == date(2026, 12, 12)


def test_system_clock_is_aware() -> None:
    assert SystemClock().now().tzinfo == UTC
