"""Market-data source ports."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Protocol

from swing_edge.domain.chance.buy_time import MinuteBar
from swing_edge.domain.market.adjustment import CorporateAction
from swing_edge.domain.market.events import CorporateEvent
from swing_edge.domain.market.flows import Deal, FiiDiiFlow
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot
from swing_edge.domain.market.models import Candle, DeliveryRecord, IndexBar, Symbol
from swing_edge.domain.market.news import NewsItem, Sentiment
from swing_edge.domain.signals.quality import BanEntry, SurveillanceEntry


class BhavcopySource(Protocol):
    """Daily end-of-day candles for every listed stock (survivorship-free)."""

    def candles_for(self, day: date) -> list[Candle] | None:
        """Candles for `day`, or None if the exchange published no file (non-trading day).

        Raises `DataSourceError` when the source fails, so a failure is never read as a holiday.
        """
        ...


class ExchangeActionSource(Protocol):
    """Splits and bonuses published by the exchange, for all symbols at once."""

    def actions_between(self, start: date, end: date) -> list[CorporateAction]:
        """Actions with ex-date in [start, end]. Raises `DataSourceError`."""
        ...


class SplitSource(Protocol):
    """Splits and bonuses for one symbol, from an outside source."""

    def splits_for(self, symbol: str) -> list[CorporateAction]:
        """All known actions (empty if none or unknown symbol). Raises `DataSourceError`."""
        ...


class IndexSource(Protocol):
    """Daily closes of every NSE index, including India VIX."""

    def bars_for(self, day: date) -> list[IndexBar] | None:
        """Bars for `day`, or None on a non-trading day. Raises `DataSourceError`."""
        ...


class DeliverySource(Protocol):
    """Daily security-wise delivery position."""

    def delivery_for(self, day: date) -> list[DeliveryRecord] | None:
        """Records for `day`, or None on a non-trading day. Raises `DataSourceError`."""
        ...


class BackupCloseSource(Protocol):
    """A second, independent source of daily closes (split-adjusted), used for validation."""

    def closes_for(self, symbols: list[str], day: date) -> dict[str, float]:
        """Closes on `day` for the symbols it knows. Raises `DataSourceError`."""
        ...


class LivePriceSource(Protocol):
    """Last traded prices during market hours (read-only broker data)."""

    def last_prices(self, symbols: Sequence[str]) -> dict[str, Decimal]:
        """Latest price for the symbols it knows. Raises `DataSourceError`."""
        ...


class MinuteBarSource(Protocol):
    """One-minute bars of one stock and day (v3 buy-time study, ADR 0011)."""

    def bars_for(self, symbol: str, day: date) -> list[MinuteBar]:
        """Oldest first; [] when the source has none. Raises `DataSourceError`."""
        ...


class EventSource(Protocol):
    """Results dates, board meetings and ex-dates, with announcement dates."""

    def events_for_year(self, year: int) -> list[CorporateEvent]:
        """All events dated in `year`. Raises `DataSourceError`."""
        ...


class FundamentalsSource(Protocol):
    def snapshot(self, symbol: str, as_of: date) -> FundamentalsSnapshot | None:
        """What the source shows today, or None if it has nothing. Raises `DataSourceError`."""
        ...


class IndexBackupSource(Protocol):
    """Second source of daily index bars, used only to fill days NSE files lack."""

    def bars_between(self, index_name: str, start: date, end: date) -> list[IndexBar]:
        """Bars for a canonical index name (e.g. NIFTY 50). Raises `DataSourceError`."""
        ...


class BanSource(Protocol):
    def bans_for(self, day: date) -> list[BanEntry] | None:
        """F&O ban list for `day` ([] = none banned, None = no file). Raises `DataSourceError`."""
        ...


class SurveillanceSource(Protocol):
    def entries_on(self, as_of: date) -> list[SurveillanceEntry]:
        """Today's ASM/GSM lists. Raises `DataSourceError`."""
        ...


class SymbolSource(Protocol):
    def symbols(self) -> list[Symbol]:
        """Every known listed symbol with its ISIN."""
        ...


class FlowSource(Protocol):
    def fii_dii(self) -> list[FiiDiiFlow]:
        """Latest day's FII/DII totals. Raises `DataSourceError`."""
        ...

    def deals(self) -> list[Deal]:
        """Today's bulk and block deals."""
        ...


class Notifier(Protocol):
    def send(self, text: str) -> None:
        """Deliver a short plain-text message. Raises `DataSourceError` on failure."""
        ...


class NewsSource(Protocol):
    """Company news or filings announced in a window of days."""

    def window(self, start: date, end: date) -> list[NewsItem]:
        """Items announced from `start` to `end` (inclusive). Raises `DataSourceError`."""
        ...


class SentimentScorer(Protocol):
    """Reads financial text and returns a sentiment per text (e.g. FinBERT)."""

    def score(self, texts: Sequence[str]) -> list[Sentiment]:
        """One `Sentiment` per text, same order."""
        ...
