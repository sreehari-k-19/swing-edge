"""SQL implementations of the storage ports."""

from collections.abc import Iterable, Iterator, Sequence
from datetime import date
from itertools import batched
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from swing_edge.domain.market.adjustment import ActionKind, CorporateAction, FactorSegment
from swing_edge.domain.market.models import Candle, DeliveryRecord, IndexBar
from swing_edge.infrastructure.persistence.orm import (
    Base,
    CorpActionRow,
    DeliveryRow,
    IndexDailyRow,
    PriceDailyRow,
)

# Keeps each statement under SQLite's bound-parameter limit.
_BATCH_ROWS = 1000
_PRICE_FIELDS = ("open", "high", "low", "close", "volume", "turnover")


class SqlPriceRepository:
    """`PriceRepository` on SQLite. Postgres needs only the upsert dialect swapped."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def upsert_candles(self, candles: Iterable[Candle]) -> int:
        with self._sessions.begin() as session:
            return _upsert(
                session,
                PriceDailyRow,
                _candle_rows(candles),
                ("symbol", "trade_date"),
                _PRICE_FIELDS,
            )

    def get_candles(
        self, symbol: str, start: date, end: date, *, adjusted: bool = False
    ) -> list[Candle]:
        query = (
            select(PriceDailyRow)
            .where(PriceDailyRow.symbol == symbol)
            .where(PriceDailyRow.trade_date.between(start, end))
            .order_by(PriceDailyRow.trade_date)
        )
        with self._sessions() as session:
            return [_to_candle(row, adjusted=adjusted) for row in session.scalars(query)]

    def symbols(self) -> list[str]:
        with self._sessions() as session:
            query = select(PriceDailyRow.symbol).distinct().order_by(PriceDailyRow.symbol)
            return list(session.scalars(query))

    def liquid_symbols(self, min_avg_turnover: float, window_days: int) -> list[str]:
        query = text(
            """
            SELECT DISTINCT symbol FROM (
                SELECT symbol, AVG(turnover) OVER (
                    PARTITION BY symbol ORDER BY trade_date
                    ROWS BETWEEN :preceding PRECEDING AND CURRENT ROW
                ) AS avg_turnover
                FROM prices_daily
            ) WHERE avg_turnover >= :min_avg ORDER BY symbol
            """
        )
        params = {"preceding": window_days - 1, "min_avg": min_avg_turnover}
        with self._sessions() as session:
            return list(session.scalars(query, params))

    def apply_adjustment(self, symbol: str, segments: Sequence[FactorSegment]) -> None:
        table = PriceDailyRow
        with self._sessions.begin() as session:
            session.execute(update(table).where(table.symbol == symbol).values(adj_factor=1.0))
            for seg in segments:
                stmt = update(table).where(table.symbol == symbol, table.trade_date < seg.end)
                if seg.start is not None:
                    stmt = stmt.where(table.trade_date >= seg.start)
                session.execute(stmt.values(adj_factor=seg.factor))

    def trade_dates(self, start: date, end: date) -> set[date]:
        with self._sessions() as session:
            return _trade_dates(session, PriceDailyRow.trade_date, start, end)

    def latest_trade_date(self) -> date | None:
        with self._sessions() as session:
            return session.scalar(select(func.max(PriceDailyRow.trade_date)))


def _upsert(
    session: Session,
    table: type[Base],
    rows: Iterable[dict[str, Any]],
    keys: Sequence[str],
    fields: Sequence[str],
) -> int:
    """Insert or update on the key columns, in batches."""
    written = 0
    for batch in batched(rows, _BATCH_ROWS):
        stmt = sqlite_insert(table).values(list(batch))
        stmt = stmt.on_conflict_do_update(
            index_elements=list(keys), set_={name: stmt.excluded[name] for name in fields}
        )
        session.execute(stmt)
        written += len(batch)
    return written


def _trade_dates(session: Session, column: Any, start: date, end: date) -> set[date]:
    # Any: SQLAlchemy column attribute of any mapped table.
    return set(session.scalars(select(column).where(column.between(start, end)).distinct()))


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


def _to_candle(row: PriceDailyRow, *, adjusted: bool) -> Candle:
    f = row.adj_factor if adjusted else 1.0
    return Candle(
        symbol=row.symbol,
        trade_date=row.trade_date,
        open=row.open * f,
        high=row.high * f,
        low=row.low * f,
        close=row.close * f,
        volume=round(row.volume / f),
        turnover=row.turnover,
    )


class SqlCorporateActionRepository:
    """`CorporateActionRepository` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def replace_for_symbol(self, symbol: str, actions: Sequence[CorporateAction]) -> None:
        with self._sessions.begin() as session:
            session.execute(delete(CorpActionRow).where(CorpActionRow.symbol == symbol))
            session.add_all(
                CorpActionRow(
                    symbol=a.symbol,
                    ex_date=a.ex_date,
                    action_type=a.kind.value,
                    ratio=a.ratio,
                    source=a.source,
                )
                for a in actions
            )

    def actions_for(self, symbol: str) -> list[CorporateAction]:
        query = (
            select(CorpActionRow)
            .where(CorpActionRow.symbol == symbol)
            .order_by(CorpActionRow.ex_date)
        )
        with self._sessions() as session:
            return [
                CorporateAction(r.symbol, r.ex_date, ActionKind(r.action_type), r.ratio, r.source)
                for r in session.scalars(query)
            ]


class SqlIndexRepository:
    """`IndexRepository` on SQLite."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def upsert_bars(self, bars: Sequence[IndexBar]) -> int:
        rows = (
            {
                "index_name": b.index_name,
                "trade_date": b.trade_date,
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
            }
            for b in bars
        )
        with self._sessions.begin() as session:
            return _upsert(
                session,
                IndexDailyRow,
                rows,
                ("index_name", "trade_date"),
                ("open", "high", "low", "close"),
            )

    def get_bars(self, index_name: str, start: date, end: date) -> list[IndexBar]:
        t = IndexDailyRow
        query = (
            select(t)
            .where(t.index_name == index_name, t.trade_date.between(start, end))
            .order_by(t.trade_date)
        )
        with self._sessions() as session:
            return [
                IndexBar(r.index_name, r.trade_date, r.open, r.high, r.low, r.close)
                for r in session.scalars(query)
            ]

    def trade_dates(self, start: date, end: date) -> set[date]:
        with self._sessions() as session:
            return _trade_dates(session, IndexDailyRow.trade_date, start, end)


class SqlDeliveryRepository:
    """`DeliveryRepository` on SQLite."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def upsert_delivery(self, records: Sequence[DeliveryRecord]) -> int:
        rows = (
            {
                "symbol": r.symbol,
                "trade_date": r.trade_date,
                "traded_qty": r.traded_qty,
                "deliverable_qty": r.deliverable_qty,
                "delivery_pct": r.delivery_pct,
            }
            for r in records
        )
        with self._sessions.begin() as session:
            return _upsert(
                session,
                DeliveryRow,
                rows,
                ("symbol", "trade_date"),
                ("traded_qty", "deliverable_qty", "delivery_pct"),
            )

    def get_delivery(self, symbol: str, start: date, end: date) -> list[DeliveryRecord]:
        t = DeliveryRow
        query = (
            select(t)
            .where(t.symbol == symbol, t.trade_date.between(start, end))
            .order_by(t.trade_date)
        )
        with self._sessions() as session:
            return [
                DeliveryRecord(
                    r.symbol, r.trade_date, r.traded_qty, r.deliverable_qty, r.delivery_pct
                )
                for r in session.scalars(query)
            ]

    def trade_dates(self, start: date, end: date) -> set[date]:
        with self._sessions() as session:
            return _trade_dates(session, DeliveryRow.trade_date, start, end)
