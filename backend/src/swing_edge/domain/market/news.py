"""Company news and filings, with point-in-time `known_from`. Pure.

An item published after the 15:30 IST close cannot affect that day's close-based
decisions, so it counts as known from the next calendar day.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from swing_edge.core.clock import IST
from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import validate_ticker

MARKET_CLOSE = time(15, 30)  # spec: NSE cash market close, IST


def known_from_for(published_at: datetime) -> date:
    """First market date on whose close the item can be used (no look-ahead)."""
    local = published_at.astimezone(IST)
    if local.time() > MARKET_CLOSE:
        return local.date() + timedelta(days=1)
    return local.date()


@dataclass(frozen=True, slots=True)
class NewsItem:
    uid: str  # unique per source, e.g. "nse:106885487"
    symbol: str
    published_at: datetime  # timezone-aware
    source: str
    category: str
    title: str
    text: str
    url: str | None
    known_from: date = field(init=False)

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if self.published_at.tzinfo is None:
            raise InvalidModelError(f"{self.uid}: published_at needs a timezone")
        object.__setattr__(self, "known_from", known_from_for(self.published_at))
