"""Company news and filings, with point-in-time `known_from`. Pure.

An item published after the 15:30 IST close cannot affect that day's close-based
decisions, so it counts as known from the next calendar day.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import StrEnum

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


class SentimentLabel(StrEnum):
    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"


@dataclass(frozen=True, slots=True)
class Sentiment:
    """FinBERT reading of one item. `score` = p(positive) - p(negative), in [-1, 1]."""

    label: SentimentLabel
    score: float

    def __post_init__(self) -> None:
        if not -1.0 <= self.score <= 1.0:
            raise InvalidModelError(f"sentiment score {self.score} outside [-1, 1]")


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
    sentiment: Sentiment | None = None  # FinBERT, once scored
    known_from: date = field(init=False)

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if self.published_at.tzinfo is None:
            raise InvalidModelError(f"{self.uid}: published_at needs a timezone")
        object.__setattr__(self, "known_from", known_from_for(self.published_at))


def sentiment_text(item: NewsItem) -> str:
    """What FinBERT reads: the filing category, then its summary text."""
    parts = [p for p in (item.category.strip(), item.text.strip()) if p]
    return ". ".join(parts) or item.title


# Routine compliance filings: they say nothing about risk or business, and some distort
# FinBERT (a "Trading Window" closure notice scores about -0.4). Kept out of AI prompts,
# filing counts and mood on cards. Matched on the category, case-insensitive.
ROUTINE_FILINGS = (
    "analysts/institutional investor meet",
    "copy of newspaper publication",
    "shareholders meeting",
    "trading window",
    "certificate under sebi (depositories",
    "esop/esos/esps",
    "record date",
    "monitoring agency report",
)


def is_routine_filing(category: str) -> bool:
    text = category.lower()
    return any(text.startswith(r) for r in ROUTINE_FILINGS)


def material(items: list[NewsItem]) -> list[NewsItem]:
    """Filings that may matter: routine compliance notices removed."""
    return [i for i in items if not is_routine_filing(i.category)]
