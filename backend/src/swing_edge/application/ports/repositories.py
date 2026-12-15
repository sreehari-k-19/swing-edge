"""Storage ports. Use cases depend on these Protocols, never on SQLAlchemy."""

from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

import pandas as pd

from swing_edge.domain.alerts.rules import Alert
from swing_edge.domain.journal.fills import Fill
from swing_edge.domain.live.book import LiveFill
from swing_edge.domain.market.adjustment import CorporateAction, FactorSegment
from swing_edge.domain.market.events import CorporateEvent
from swing_edge.domain.market.flows import Deal, FiiDiiFlow
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot
from swing_edge.domain.market.models import Candle, DeliveryRecord, IndexBar, Symbol
from swing_edge.domain.market.news import NewsItem, Sentiment
from swing_edge.domain.portfolio.paper_trades import PaperFill
from swing_edge.domain.portfolio.rebalance import RebalanceCard
from swing_edge.domain.signals.quality import BanEntry, SurveillanceEntry


class PriceRepository(Protocol):
    """Daily raw (unadjusted) candles."""

    def upsert_candles(self, candles: Iterable[Candle]) -> int:
        """Insert or replace by (symbol, trade_date). Returns rows written."""
        ...

    def get_candles(
        self, symbol: str, start: date, end: date, *, adjusted: bool = False
    ) -> list[Candle]:
        """Candles for one symbol in [start, end], oldest first. `adjusted` applies splits/bonus."""
        ...

    def symbols(self) -> list[str]:
        """Every symbol with at least one candle."""
        ...

    def closes_on(self, day: date, *, adjusted: bool = False) -> dict[str, float]:
        """Close per symbol on `day` (empty if no data)."""
        ...

    def previous_trade_date(self, day: date) -> date | None:
        """The latest date with candles strictly before `day`."""
        ...

    def load_frame(self, start: date, end: date) -> pd.DataFrame:
        """Raw rows in [start, end] as columns symbol, trade_date, close, turnover."""
        ...

    def liquid_symbols(self, min_avg_turnover: float, window_days: int) -> list[str]:
        """Symbols whose rolling average turnover reached `min_avg_turnover` on any day."""
        ...

    def apply_adjustment(self, symbol: str, segments: Sequence[FactorSegment]) -> None:
        """Reset the symbol's factors to 1.0, then write each segment's factor."""
        ...

    def trade_dates(self, start: date, end: date) -> set[date]:
        """Dates in [start, end] that already have candles."""
        ...

    def latest_trade_date(self) -> date | None:
        """Most recent date with any candle, or None if empty."""
        ...


class CorporateActionRepository(Protocol):
    def replace_for_symbol(self, symbol: str, actions: Sequence[CorporateAction]) -> None:
        """Make the stored actions for `symbol` exactly `actions`."""
        ...

    def actions_for(self, symbol: str) -> list[CorporateAction]:
        """Stored actions, oldest first."""
        ...


class IndexRepository(Protocol):
    def upsert_bars(self, bars: Sequence[IndexBar]) -> int:
        """Insert or replace by (index_name, trade_date). Returns rows written."""
        ...

    def names_on(self, day: date) -> set[str]:
        """Index names that have a bar on `day`."""
        ...

    def get_bars(self, index_name: str, start: date, end: date) -> list[IndexBar]:
        """Bars in [start, end], oldest first."""
        ...

    def trade_dates(self, start: date, end: date) -> set[date]:
        """Dates in [start, end] that already have bars."""
        ...


class DeliveryRepository(Protocol):
    def upsert_delivery(self, records: Sequence[DeliveryRecord]) -> int:
        """Insert or replace by (symbol, trade_date). Returns rows written."""
        ...

    def get_delivery(self, symbol: str, start: date, end: date) -> list[DeliveryRecord]:
        """Records in [start, end], oldest first."""
        ...

    def delivery_frame(self, start: date, end: date) -> pd.DataFrame:
        """All records in [start, end]: columns trade_date, symbol, delivery_pct."""
        ...

    def trade_dates(self, start: date, end: date) -> set[date]:
        """Dates in [start, end] that already have records."""
        ...


class UniverseRepository(Protocol):
    def replace_range(self, start: date, end: date, members: pd.DataFrame) -> int:
        """Make stored members for [start, end] exactly `members` (universe MEMBER_COLUMNS)."""
        ...

    def members_on(self, day: date) -> list[str]:
        """Universe symbols on `day`, sorted."""
        ...

    def members_between(self, start: date, end: date) -> dict[date, frozenset[str]]:
        """Universe members for every stored day in [start, end]."""
        ...

    def daily_counts(self, start: date, end: date) -> dict[date, int]:
        """Number of members per stored day in [start, end]."""
        ...


class EventRepository(Protocol):
    def replace_year(self, year: int, events: Sequence[CorporateEvent]) -> int:
        """Make stored events dated in `year` exactly `events`."""
        ...

    def events_between(self, start: date, end: date) -> list[CorporateEvent]:
        """Events dated in [start, end], ordered by symbol and date."""
        ...


class FundamentalsRepository(Protocol):
    def upsert_snapshots(self, snapshots: Sequence[FundamentalsSnapshot]) -> int:
        """Insert or replace by (symbol, as_of, source)."""
        ...

    def latest_known(self, symbol: str, day: date) -> FundamentalsSnapshot | None:
        """Newest snapshot taken on or before `day`."""
        ...

    def latest_as_of(self) -> date | None:
        """Date of the most recent snapshot of any symbol."""
        ...

    def sector_snapshots(self, sector: str, day: date) -> list[FundamentalsSnapshot]:
        """Newest snapshot on or before `day` for each symbol of `sector`."""
        ...


class BanRepository(Protocol):
    def upsert_bans(self, entries: Sequence[BanEntry]) -> int: ...

    def banned_on(self, day: date) -> set[str]: ...

    def bans_between(self, start: date, end: date) -> dict[date, frozenset[str]]: ...

    def trade_dates(self, start: date, end: date) -> set[date]: ...


class SurveillanceRepository(Protocol):
    def replace_day(self, as_of: date, entries: Sequence[SurveillanceEntry]) -> int: ...

    def symbols_on(self, day: date) -> set[str] | None:
        """Symbols under surveillance per the latest snapshot on or before `day`.

        None if no snapshot exists that early (history unknown).
        """
        ...


class SymbolRepository(Protocol):
    def upsert_symbols(self, symbols: Sequence[Symbol]) -> int: ...

    def isins(self) -> dict[str, str | None]:
        """Ticker -> ISIN for every stored symbol."""
        ...


class FlowRepository(Protocol):
    def upsert_fii_dii(self, flows: Sequence[FiiDiiFlow]) -> int: ...

    def upsert_deals(self, deals: Sequence[Deal]) -> int: ...


@dataclass(frozen=True, slots=True)
class PaperPosition:
    symbol: str
    quantity: int
    entry_date: date
    entry_price: Decimal


@dataclass(frozen=True, slots=True)
class PaperAccount:
    started_on: date
    capital: Decimal
    cash: Decimal


class PaperRepository(Protocol):
    def account(self) -> PaperAccount | None: ...

    def open_account(self, started_on: date, capital: Decimal) -> None: ...

    def positions(self) -> dict[str, PaperPosition]: ...

    def save_state(
        self,
        cash: Decimal,
        positions: Sequence[PaperPosition],
        fills: Sequence[PaperFill] = (),
    ) -> None:
        """Replace cash and all positions, and add `fills`, in one transaction."""
        ...

    def fills(self) -> list[PaperFill]:
        """Every paper fill, oldest first (the paper trade history)."""
        ...

    def save_card(self, card: RebalanceCard) -> None: ...

    def pending_card(self) -> RebalanceCard | None: ...

    def latest_card(self) -> tuple[RebalanceCard, str] | None:
        """Newest card and its status."""
        ...

    def mark_filled(self, as_of: date, filled_on: date) -> None: ...

    def cards(self) -> list[RebalanceCard]:
        """All cards, oldest first."""
        ...

    def record_equity(self, day: date, equity: Decimal, cash: Decimal) -> None: ...

    def equity_curve(self) -> dict[date, Decimal]: ...


@dataclass(frozen=True, slots=True)
class ChanceAccount:
    started_on: date
    capital: Decimal


class ChancePaperRepository(Protocol):
    """The v3 paper account and its Start/Stop switch (ADR 0011)."""

    def account(self) -> ChanceAccount | None: ...

    def open_account(self, started_on: date, capital: Decimal) -> None:
        """Open (or reset) the account; the switch log is cleared and the lane is on."""
        ...

    def set_enabled(self, day: date, enabled: bool) -> None: ...

    def switches(self) -> list[tuple[date, bool]]:
        """Switch events, oldest first."""
        ...


class JournalRepository(Protocol):
    def add_fill(self, fill: Fill) -> None: ...

    def fills(self) -> list[Fill]: ...


class AlertLog(Protocol):
    def record(self, alerts: Sequence[Alert]) -> None: ...

    def last_sent(self, since: date) -> dict[tuple[str, str | None], tuple[date, int]]:
        """Newest (day, level) per alert key sent on or after `since`."""
        ...

    def recent(self, since: date) -> list[Alert]:
        """Alerts sent on or after `since`, newest first."""
        ...


class NewsRepository(Protocol):
    def add(self, items: Sequence[NewsItem]) -> int:
        """Store new items; an item already stored (same uid) is skipped. Returns rows added."""
        ...

    def news_for(self, symbols: Set[str] | None, start: date, end: date) -> list[NewsItem]:
        """Items with `known_from` in [start, end], oldest first; all symbols when None."""
        ...

    def latest_known(self) -> date | None: ...

    def unscored(self, limit: int, symbols: Set[str] | None = None) -> list[NewsItem]:
        """Up to `limit` items without a sentiment yet, newest first (recent news matters most)."""
        ...

    def set_sentiment(self, scores: Mapping[str, Sentiment]) -> None:
        """Store sentiment by item uid."""
        ...

    def counts(self) -> tuple[int, int]:
        """(items stored, items with a sentiment)."""
        ...

    def score_frame(self, start: date, end: date) -> pd.DataFrame:
        """Scored items known in [start, end]: columns known_from, symbol, score."""
        ...


class LiveLedgerRepository(Protocol):
    """Live paper fills of every live lane (ADR 0015)."""

    def fills(self) -> list[LiveFill]:
        """Oldest first."""
        ...

    def add(self, fill: LiveFill) -> bool:
        """Store the fill; False (and nothing stored) when that lane/day/stock/side exists."""
        ...
