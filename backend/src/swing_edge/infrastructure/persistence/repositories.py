"""SQL implementations of the storage ports."""

from collections.abc import Iterable, Iterator
from datetime import date
from itertools import batched
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from swing_edge.domain.market.models import Candle
from swing_edge.infrastructure.persistence.orm import PriceDailyRow

# Keeps each statement under SQLite's bound-parameter limit.
_BATCH_ROWS = 1000
_PRICE_FIELDS = ("open", "high", "low", "close", "volume", "turnover")


class SqlPriceRepository:
    """`PriceRepository` on SQLite. Postgres needs only the upsert dialect swapped."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def upsert_candles(self, candles: Iterable[Candle]) -> int:
        written = 0
        with self._sessions.begin() as session:
            for batch in batched(_candle_rows(candles), _BATCH_ROWS):
                stmt = sqlite_insert(PriceDailyRow).values(list(batch))
                stmt = stmt.on_conflict_do_update(
                    index_elements=[PriceDailyRow.symbol, PriceDailyRow.trade_date],
                    set_={name: stmt.excluded[name] for name in _PRICE_FIELDS},
                )
                session.execute(stmt)
                written += len(batch)
        return written

    def get_candles(self, symbol: str, start: date, end: date) -> list[Candle]:
        query = (
            select(PriceDailyRow)
            .where(PriceDailyRow.symbol == symbol)
            .where(PriceDailyRow.trade_date.between(start, end))
            .order_by(PriceDailyRow.trade_date)
        )
        with self._sessions() as session:
            return [_to_candle(row) for row in session.scalars(query)]

    def latest_trade_date(self) -> date | None:
        with self._sessions() as session:
            return session.scalar(select(func.max(PriceDailyRow.trade_date)))


def _candle_rows(candles: Iterable[Candle]) -> Iterator[dict[str, Any]]:
    for c in candles:
        yield {
            "symbol": c.symbol,
            "trade_date": c.trade_date,
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
            "turnover": c.turnover,
        }


def _to_candle(row: PriceDailyRow) -> Candle:
    return Candle(
        symbol=row.symbol,
        trade_date=row.trade_date,
        open=row.open,
        high=row.high,
        low=row.low,
        close=row.close,
        volume=row.volume,
        turnover=row.turnover,
    )
