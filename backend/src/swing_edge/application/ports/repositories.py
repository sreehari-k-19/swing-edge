"""Storage ports. Use cases depend on these Protocols, never on SQLAlchemy."""

from collections.abc import Iterable, Sequence
from datetime import date
from typing import Protocol

from swing_edge.domain.market.adjustment import CorporateAction, FactorSegment
from swing_edge.domain.market.models import Candle, DeliveryRecord, IndexBar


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

    def trade_dates(self, start: date, end: date) -> set[date]:
        """Dates in [start, end] that already have records."""
        ...
