"""Storage ports. Use cases depend on these Protocols, never on SQLAlchemy."""

from collections.abc import Iterable
from datetime import date
from typing import Protocol

from swing_edge.domain.market.models import Candle


class PriceRepository(Protocol):
    """Daily raw (unadjusted) candles."""

    def upsert_candles(self, candles: Iterable[Candle]) -> int:
        """Insert or replace by (symbol, trade_date). Returns rows written."""
        ...

    def get_candles(self, symbol: str, start: date, end: date) -> list[Candle]:
        """Candles for one symbol in [start, end], oldest first."""
        ...

    def latest_trade_date(self) -> date | None:
        """Most recent date with any candle, or None if empty."""
        ...
