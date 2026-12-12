"""Time helpers. Timestamps are stored in UTC; market dates are IST calendar dates.

Trading-day logic (NSE holidays) lives in the trading calendar, not here.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from swing_edge.core.errors import NaiveDatetimeError

IST = ZoneInfo("Asia/Kolkata")
MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)


class Clock(Protocol):
    """Source of the current time. Inject it; never call `datetime.now()` in logic."""

    def now(self) -> datetime:
        """Current time, timezone-aware, in UTC."""
        ...


class SystemClock:
    """Real wall-clock time."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class FixedClock:
    """Frozen clock for tests and backtests."""

    def __init__(self, at: datetime) -> None:
        self._at = ensure_aware(at).astimezone(UTC)

    def now(self) -> datetime:
        return self._at

    def advance(self, delta: timedelta) -> None:
        self._at += delta


def ensure_aware(moment: datetime) -> datetime:
    """Reject naive datetimes; they are the main source of time-zone bugs."""
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise NaiveDatetimeError(f"datetime must be timezone-aware: {moment!r}")
    return moment


def to_ist(moment: datetime) -> datetime:
    """Same instant, shown in India time."""
    return ensure_aware(moment).astimezone(IST)


def market_date(moment: datetime) -> date:
    """The IST calendar date of an instant (what NSE calls 'today')."""
    return to_ist(moment).date()


def is_after_close(moment: datetime) -> bool:
    """True once the cash market has closed for that IST day."""
    return to_ist(moment).time() >= MARKET_CLOSE
