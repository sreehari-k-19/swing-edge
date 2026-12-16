"""SQL implementations of the storage ports."""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence, Set
from datetime import UTC, date
from decimal import Decimal
from itertools import batched
from typing import Any

import pandas as pd
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from swing_edge.application.jobs import StepRecord
from swing_edge.application.ports.repositories import (
    ChanceAccount,
    PaperAccount,
    PaperPosition,
)
from swing_edge.core.log import get_logger
from swing_edge.domain.ai.news_check import NewsCheck, RedFlag, Verdict
from swing_edge.domain.ai.picks import AiPick, AiPickList, PickAdvice, SizeHint, TimingHint
from swing_edge.domain.ai.plan import MAX_HOLD_WEEKS, AiPlan, Entry, PlanLine
from swing_edge.domain.ai.veto import Veto, VetoList
from swing_edge.domain.alerts.rules import Alert, AlertKind, Urgency
from swing_edge.domain.journal.fills import Fill
from swing_edge.domain.live.book import LiveFill
from swing_edge.domain.market.adjustment import ActionKind, CorporateAction, FactorSegment
from swing_edge.domain.market.events import CorporateEvent, EventKind
from swing_edge.domain.market.flows import Deal, FiiDiiFlow
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot
from swing_edge.domain.market.models import Candle, DeliveryRecord, IndexBar, Symbol
from swing_edge.domain.market.news import NewsItem, Sentiment, SentimentLabel
from swing_edge.domain.portfolio.paper_trades import PaperFill, Side
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.domain.signals.quality import BanEntry, SurveillanceEntry
from swing_edge.infrastructure.persistence.orm import (
    AiPickListRow,
    AiPlanRow,
    AiSwingPlanRow,
    AiVetoRow,
    AlertSentRow,
    Base,
    ChancePaperAccountRow,
    ChancePaperSwitchRow,
    CorpActionRow,
    DealRow,
    DeliveryRow,
    EventRow,
    FiiDiiRow,
    FillRow,
    FnoBanRow,
    FundamentalsRow,
    IndexDailyRow,
    JobRunRow,
    LivePaperFillRow,
    NewsCheckRow,
    NewsRow,
    PaperAccountRow,
    PaperEquityRow,
    PaperFillRow,
    PaperPositionRow,
    PriceDailyRow,
    RebalanceCardRow,
    SurveillanceRow,
    SurveillanceSnapshotRow,
    SymbolRow,
    UniverseRow,
)

log = get_logger(__name__)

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

    def closes_on(self, day: date, *, adjusted: bool = False) -> dict[str, float]:
        t = PriceDailyRow
        value = t.close * t.adj_factor if adjusted else t.close
        with self._sessions() as session:
            rows = session.execute(select(t.symbol, value).where(t.trade_date == day)).all()
        return {symbol: float(close) for symbol, close in rows}

    def previous_trade_date(self, day: date) -> date | None:
        query = select(func.max(PriceDailyRow.trade_date)).where(PriceDailyRow.trade_date < day)
        with self._sessions() as session:
            return session.scalar(query)

    def load_frame(self, start: date, end: date) -> pd.DataFrame:
        t = PriceDailyRow
        query = select(t.symbol, t.trade_date, t.close, t.turnover).where(
            t.trade_date.between(start, end)
        )
        with self._sessions() as session:
            rows = session.execute(query).all()
        return pd.DataFrame(rows, columns=["symbol", "trade_date", "close", "turnover"])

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


def _group_by_day(sessions: sessionmaker[Session], query: Any) -> dict[date, frozenset[str]]:
    # Any: a two-column (date, symbol) SQLAlchemy select.
    grouped: dict[date, set[str]] = defaultdict(set)
    with sessions() as session:
        for day, symbol in session.execute(query):
            grouped[day].add(symbol)
    return {day: frozenset(symbols) for day, symbols in grouped.items()}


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

    def names_on(self, day: date) -> set[str]:
        t = IndexDailyRow
        with self._sessions() as session:
            return set(session.scalars(select(t.index_name).where(t.trade_date == day)))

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

    def delivery_frame(self, start: date, end: date) -> pd.DataFrame:
        t = DeliveryRow
        query = select(t.trade_date, t.symbol, t.delivery_pct).where(
            t.trade_date.between(start, end)
        )
        with self._sessions() as session:
            rows = session.execute(query).all()
        return pd.DataFrame(rows, columns=["trade_date", "symbol", "delivery_pct"])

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


class SqlUniverseRepository:
    """`UniverseRepository` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def replace_range(self, start: date, end: date, members: pd.DataFrame) -> int:
        rows = [
            {
                "trade_date": pd.Timestamp(day).date(),
                "symbol": str(symbol),
                "avg_turnover": float(avg),
                "close": float(close),
            }
            for day, symbol, avg, close in zip(
                members["trade_date"].tolist(),
                members["symbol"].tolist(),
                members["avg_turnover"].tolist(),
                members["close"].tolist(),
                strict=True,
            )
        ]
        t = UniverseRow
        with self._sessions.begin() as session:
            session.execute(delete(t).where(t.trade_date.between(start, end)))
            for batch in batched(rows, _BATCH_ROWS):
                session.execute(sqlite_insert(t).values(list(batch)))
        return len(rows)

    def members_on(self, day: date) -> list[str]:
        t = UniverseRow
        query = select(t.symbol).where(t.trade_date == day).order_by(t.symbol)
        with self._sessions() as session:
            return list(session.scalars(query))

    def members_between(self, start: date, end: date) -> dict[date, frozenset[str]]:
        t = UniverseRow
        query = select(t.trade_date, t.symbol).where(t.trade_date.between(start, end))
        return _group_by_day(self._sessions, query)

    def daily_counts(self, start: date, end: date) -> dict[date, int]:
        t = UniverseRow
        query = (
            select(t.trade_date, func.count())
            .where(t.trade_date.between(start, end))
            .group_by(t.trade_date)
        )
        with self._sessions() as session:
            return {day: int(count) for day, count in session.execute(query).all()}


class SqlEventRepository:
    """`EventRepository` on SQL."""

    SOURCE = "nse"

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def replace_year(self, year: int, events: Sequence[CorporateEvent]) -> int:
        t = EventRow
        rows = [
            {
                "symbol": e.symbol,
                "event_date": e.event_date,
                "event_type": e.kind.value,
                "known_from": e.known_from,
                "description": e.detail,
                "source": self.SOURCE,
            }
            for e in events
        ]
        start, end = date(year, 1, 1), date(year, 12, 31)
        with self._sessions.begin() as session:
            session.execute(delete(t).where(t.event_date.between(start, end)))
            for batch in batched(rows, _BATCH_ROWS):
                session.execute(sqlite_insert(t).values(list(batch)))
        return len(rows)

    def events_between(self, start: date, end: date) -> list[CorporateEvent]:
        t = EventRow
        query = (
            select(t)
            .where(t.event_date.between(start, end))
            .order_by(t.symbol, t.event_date, t.event_type)
        )
        with self._sessions() as session:
            return [
                CorporateEvent(
                    r.symbol,
                    r.event_date,
                    EventKind(r.event_type),
                    r.known_from,
                    r.description or "",
                )
                for r in session.scalars(query)
            ]


_SNAPSHOT_FIELDS = (
    "roe_pct",
    "debt_to_equity",
    "sales_growth_pct",
    "profit_growth_pct",
    "promoter_pledge_pct",
    "sector",
    "industry",
)


class SqlFundamentalsRepository:
    """`FundamentalsRepository` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def upsert_snapshots(self, snapshots: Sequence[FundamentalsSnapshot]) -> int:
        rows = (
            {"symbol": s.symbol, "as_of": s.as_of, "source": s.source}
            | {f: getattr(s, f) for f in _SNAPSHOT_FIELDS}
            for s in snapshots
        )
        with self._sessions.begin() as session:
            return _upsert(
                session, FundamentalsRow, rows, ("symbol", "as_of", "source"), _SNAPSHOT_FIELDS
            )

    def latest_as_of(self) -> date | None:
        with self._sessions() as session:
            return session.scalar(select(func.max(FundamentalsRow.as_of)))

    def sectors(self) -> dict[str, str]:
        """Newest known sector per symbol (for the sector cap; unknown symbols are absent)."""
        t = FundamentalsRow
        query = select(t.symbol, t.sector).where(t.sector.is_not(None)).order_by(t.as_of)
        with self._sessions() as session:
            return {row.symbol: str(row.sector) for row in session.execute(query)}

    def sector_snapshots(self, sector: str, day: date) -> list[FundamentalsSnapshot]:
        t = FundamentalsRow
        query = select(t).where(t.sector == sector, t.as_of <= day).order_by(t.as_of)
        with self._sessions() as session:
            newest = {row.symbol: row for row in session.scalars(query)}  # later rows win
        return [
            FundamentalsSnapshot(
                symbol=row.symbol,
                as_of=row.as_of,
                source=row.source,
                **{f: getattr(row, f) for f in _SNAPSHOT_FIELDS},
            )
            for row in newest.values()
        ]

    def latest_known(self, symbol: str, day: date) -> FundamentalsSnapshot | None:
        t = FundamentalsRow
        query = (
            select(t).where(t.symbol == symbol, t.as_of <= day).order_by(t.as_of.desc()).limit(1)
        )
        with self._sessions() as session:
            row = session.scalar(query)
        if row is None:
            return None
        return FundamentalsSnapshot(
            symbol=row.symbol,
            as_of=row.as_of,
            source=row.source,
            **{f: getattr(row, f) for f in _SNAPSHOT_FIELDS},
        )


class SqlBanRepository:
    """`BanRepository` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def upsert_bans(self, entries: Sequence[BanEntry]) -> int:
        rows = ({"trade_date": e.trade_date, "symbol": e.symbol} for e in entries)
        with self._sessions.begin() as session:
            written = 0
            for batch in batched(rows, _BATCH_ROWS):
                stmt = sqlite_insert(FnoBanRow).values(list(batch)).on_conflict_do_nothing()
                session.execute(stmt)
                written += len(batch)
            return written

    def bans_between(self, start: date, end: date) -> dict[date, frozenset[str]]:
        t = FnoBanRow
        query = select(t.trade_date, t.symbol).where(t.trade_date.between(start, end))
        return _group_by_day(self._sessions, query)

    def banned_on(self, day: date) -> set[str]:
        with self._sessions() as session:
            return set(session.scalars(select(FnoBanRow.symbol).where(FnoBanRow.trade_date == day)))

    def trade_dates(self, start: date, end: date) -> set[date]:
        with self._sessions() as session:
            return _trade_dates(session, FnoBanRow.trade_date, start, end)


class SqlSurveillanceRepository:
    """`SurveillanceRepository` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def replace_day(self, as_of: date, entries: Sequence[SurveillanceEntry]) -> int:
        t = SurveillanceRow
        rows = [{"as_of": e.as_of, "symbol": e.symbol, "measure": e.measure} for e in entries]
        snap = SurveillanceSnapshotRow
        with self._sessions.begin() as session:
            session.execute(delete(t).where(t.as_of == as_of))
            for batch in batched(rows, _BATCH_ROWS):
                session.execute(sqlite_insert(t).values(list(batch)))
            stmt = sqlite_insert(snap).values(as_of=as_of, entries=len(rows))
            session.execute(
                stmt.on_conflict_do_update(index_elements=[snap.as_of], set_={"entries": len(rows)})
            )
        return len(rows)

    def symbols_on(self, day: date) -> set[str] | None:
        t, snap = SurveillanceRow, SurveillanceSnapshotRow
        with self._sessions() as session:
            snapshot = session.scalar(select(func.max(snap.as_of)).where(snap.as_of <= day))
            if snapshot is None:
                return None
            return set(session.scalars(select(t.symbol).where(t.as_of == snapshot)))


class SqlSymbolRepository:
    """`SymbolRepository` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def upsert_symbols(self, symbols: Sequence[Symbol]) -> int:
        rows = ({"ticker": s.ticker, "isin": s.isin} for s in symbols)
        with self._sessions.begin() as session:
            return _upsert(session, SymbolRow, rows, ("ticker",), ("isin",))

    def isins(self) -> dict[str, str | None]:
        with self._sessions() as session:
            rows = session.execute(select(SymbolRow.ticker, SymbolRow.isin)).all()
        return {str(ticker): isin for ticker, isin in rows}


class SqlJobLog:
    """`JobLog` on the job_runs table."""

    def __init__(self, session_factory: sessionmaker[Session], job_name: str) -> None:
        self._sessions = session_factory
        self._job = job_name

    def record(self, rec: StepRecord) -> None:
        with self._sessions.begin() as session:
            session.add(
                JobRunRow(
                    job_name=f"{self._job}:{rec.name}",
                    started_at=rec.started_at,
                    finished_at=rec.finished_at,
                    status=rec.status,
                    error=None if rec.status in ("ok", "skipped") else rec.summary,
                    details={"summary": rec.summary},
                )
            )

    def recent(self, limit: int = 20) -> list[tuple[str, str, str]]:
        """(job:step, status, started_at) for the newest records."""
        t = JobRunRow
        query = select(t.job_name, t.status, t.started_at).order_by(t.id.desc()).limit(limit)
        with self._sessions() as session:
            return [(n, s, str(d)) for n, s, d in session.execute(query).all()]


class SqlFlowRepository:
    """`FlowRepository` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def upsert_fii_dii(self, flows: Sequence[FiiDiiFlow]) -> int:
        rows = (
            {
                "trade_date": f.trade_date,
                "category": f.category.value,
                "buy_value": f.buy_value,
                "sell_value": f.sell_value,
                "net_value": f.net_value,
            }
            for f in flows
        )
        with self._sessions.begin() as session:
            return _upsert(
                session,
                FiiDiiRow,
                rows,
                ("trade_date", "category"),
                ("buy_value", "sell_value", "net_value"),
            )

    def upsert_deals(self, deals: Sequence[Deal]) -> int:
        rows = (
            {
                "trade_date": d.trade_date,
                "symbol": d.symbol,
                "kind": d.kind.value,
                "client": d.client[:200],
                "side": d.side.value,
                "quantity": d.quantity,
                "price": d.price,
            }
            for d in deals
        )
        with self._sessions.begin() as session:
            return _upsert(
                session,
                DealRow,
                rows,
                ("trade_date", "symbol", "kind", "client", "side"),
                ("quantity", "price"),
            )


def _card_payload(card: RebalanceCard) -> dict[str, Any]:
    def lines(cs: tuple[CardLine, ...]) -> list[list[Any]]:
        return [[c.symbol, c.quantity, str(c.ref_price)] for c in cs]

    return {
        "regime": card.regime,
        "sells": lines(card.sells),
        "buys": lines(card.buys),
        "keeps": list(card.keeps),
        "notes": list(card.notes),
    }


def _card_from(as_of: date, payload: dict[str, Any]) -> RebalanceCard:
    def lines(rows: list[list[Any]]) -> tuple[CardLine, ...]:
        return tuple(CardLine(str(s), int(q), Decimal(str(p))) for s, q, p in rows)

    return RebalanceCard(
        as_of,
        payload.get("regime"),
        lines(payload.get("sells", [])),
        lines(payload.get("buys", [])),
        tuple(payload.get("keeps", [])),
        tuple(payload.get("notes", [])),
    )


class SqlPaperRepository:
    """`PaperRepository` on SQL."""

    ACCOUNT_ID = 1

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def account(self) -> PaperAccount | None:
        with self._sessions() as session:
            row = session.get(PaperAccountRow, self.ACCOUNT_ID)
            return None if row is None else PaperAccount(row.started_on, row.capital, row.cash)

    def open_account(self, started_on: date, capital: Decimal) -> None:
        with self._sessions.begin() as session:
            session.merge(
                PaperAccountRow(
                    id=self.ACCOUNT_ID, started_on=started_on, capital=capital, cash=capital
                )
            )
            session.execute(delete(PaperPositionRow))
            session.execute(delete(PaperFillRow))  # a reset starts a new history

    def positions(self) -> dict[str, PaperPosition]:
        with self._sessions() as session:
            return {
                r.symbol: PaperPosition(r.symbol, r.quantity, r.entry_date, r.entry_price)
                for r in session.scalars(select(PaperPositionRow))
            }

    def save_state(
        self,
        cash: Decimal,
        positions: Sequence[PaperPosition],
        fills: Sequence[PaperFill] = (),
    ) -> None:
        with self._sessions.begin() as session:
            account = session.get(PaperAccountRow, self.ACCOUNT_ID)
            if account is None:
                raise ValueError("paper account not opened")
            account.cash = cash
            session.execute(delete(PaperPositionRow))
            session.add_all(
                PaperPositionRow(
                    symbol=p.symbol,
                    quantity=p.quantity,
                    entry_date=p.entry_date,
                    entry_price=p.entry_price,
                )
                for p in positions
            )
            session.add_all(
                PaperFillRow(
                    fill_date=f.fill_date,
                    card_date=f.card_date,
                    symbol=f.symbol,
                    side=f.side.value,
                    quantity=f.quantity,
                    price=f.price,
                    costs=f.costs,
                )
                for f in fills
            )

    def fills(self) -> list[PaperFill]:
        query = select(PaperFillRow).order_by(PaperFillRow.fill_date, PaperFillRow.id)
        with self._sessions() as session:
            return [
                PaperFill(
                    r.fill_date, r.card_date, r.symbol, Side(r.side), r.quantity, r.price, r.costs
                )
                for r in session.scalars(query)
            ]

    def save_card(self, card: RebalanceCard) -> None:
        with self._sessions.begin() as session:
            session.merge(
                RebalanceCardRow(
                    as_of=card.as_of, status="pending", filled_on=None, card=_card_payload(card)
                )
            )

    def pending_card(self) -> RebalanceCard | None:
        t = RebalanceCardRow
        query = select(t).where(t.status == "pending").order_by(t.as_of.desc()).limit(1)
        with self._sessions() as session:
            row = session.scalar(query)
            return None if row is None else _card_from(row.as_of, row.card)

    def latest_card(self) -> tuple[RebalanceCard, str] | None:
        query = select(RebalanceCardRow).order_by(RebalanceCardRow.as_of.desc()).limit(1)
        with self._sessions() as session:
            row = session.scalar(query)
            return None if row is None else (_card_from(row.as_of, row.card), row.status)

    def mark_filled(self, as_of: date, filled_on: date) -> None:
        with self._sessions.begin() as session:
            row = session.get(RebalanceCardRow, as_of)
            if row is not None:
                row.status, row.filled_on = "filled", filled_on

    def cards(self) -> list[RebalanceCard]:
        query = select(RebalanceCardRow).order_by(RebalanceCardRow.as_of)
        with self._sessions() as session:
            return [_card_from(r.as_of, r.card) for r in session.scalars(query)]

    def record_equity(self, day: date, equity: Decimal, cash: Decimal) -> None:
        with self._sessions.begin() as session:
            session.merge(PaperEquityRow(day=day, equity=equity, cash=cash))

    def equity_curve(self) -> dict[date, Decimal]:
        query = select(PaperEquityRow.day, PaperEquityRow.equity).order_by(PaperEquityRow.day)
        with self._sessions() as session:
            return {d: Decimal(e) for d, e in session.execute(query).all()}


class SqlJournalRepository:
    """`JournalRepository` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def add_fill(self, fill: Fill) -> None:
        with self._sessions.begin() as session:
            session.add(
                FillRow(
                    fill_date=fill.fill_date,
                    symbol=fill.symbol,
                    side=fill.side,
                    quantity=fill.quantity,
                    price=fill.price,
                    card_date=fill.card_date,
                    note=fill.note or None,
                )
            )

    def fills(self) -> list[Fill]:
        with self._sessions() as session:
            return [
                Fill(
                    r.fill_date,
                    r.symbol,
                    r.side,
                    r.quantity,
                    Decimal(r.price),
                    r.card_date,
                    r.note or "",
                )
                for r in session.scalars(select(FillRow).order_by(FillRow.fill_date, FillRow.id))
            ]


class SqlAlertLog:
    """`AlertLog` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def record(self, alerts: Sequence[Alert]) -> None:
        with self._sessions.begin() as session:
            session.add_all(
                AlertSentRow(
                    day=a.day,
                    kind=a.kind.value,
                    symbol=a.symbol,
                    urgency=int(a.urgency),
                    level=a.level,
                    text=a.text,
                )
                for a in alerts
            )

    def last_sent(self, since: date) -> dict[tuple[str, str | None], tuple[date, int]]:
        t = AlertSentRow
        query = select(t.kind, t.symbol, t.day, t.level).where(t.day >= since).order_by(t.day)
        with self._sessions() as session:
            return {(k, s): (d, lvl) for k, s, d, lvl in session.execute(query).all()}

    def recent(self, since: date) -> list[Alert]:
        t = AlertSentRow
        query = select(t).where(t.day >= since).order_by(t.day.desc(), t.urgency.desc())
        with self._sessions() as session:
            return [
                Alert(AlertKind(r.kind), r.day, r.symbol, Urgency(r.urgency), r.text, r.level)
                for r in session.scalars(query)
            ]


class SqlNewsRepository:
    """`NewsRepository` on SQL. Times are stored in UTC."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def add(self, items: Sequence[NewsItem]) -> int:
        rows = [
            {
                "uid": i.uid,
                "symbol": i.symbol,
                "published_at": i.published_at.astimezone(UTC),
                "known_from": i.known_from,
                "source": i.source,
                "category": i.category,
                "title": i.title,
                "text": i.text,
                "url": i.url,
            }
            for i in items
        ]
        added = 0
        with self._sessions.begin() as session:
            for batch in batched(rows, _BATCH_ROWS):
                stmt = sqlite_insert(NewsRow).values(list(batch))
                result = session.execute(stmt.on_conflict_do_nothing(index_elements=["uid"]))
                added += max(result.rowcount, 0)  # type: ignore[attr-defined]
        return added

    def news_for(self, symbols: Set[str] | None, start: date, end: date) -> list[NewsItem]:
        t = NewsRow
        query = select(t).where(t.known_from.between(start, end))
        if symbols is not None:
            query = query.where(t.symbol.in_(sorted(symbols)))
        return self._items(query.order_by(t.published_at, t.uid))

    def unscored(self, limit: int, symbols: Set[str] | None = None) -> list[NewsItem]:
        t = NewsRow
        query = select(t).where(t.sentiment_label.is_(None))
        if symbols is not None:
            query = query.where(t.symbol.in_(sorted(symbols)))
        return self._items(query.order_by(t.known_from.desc(), t.id.desc()).limit(limit))

    def set_sentiment(self, scores: Mapping[str, Sentiment]) -> None:
        t = NewsRow
        with self._sessions.begin() as session:
            for uid, s in scores.items():
                session.execute(
                    update(t)
                    .where(t.uid == uid)
                    .values(sentiment_label=s.label.value, sentiment_score=s.score)
                )

    def counts(self) -> tuple[int, int]:
        t = NewsRow
        query = select(func.count(), func.count(t.sentiment_label))
        with self._sessions() as session:
            total, scored = session.execute(query).one()
        return int(total), int(scored)

    def score_frame(self, start: date, end: date) -> pd.DataFrame:
        t = NewsRow
        query = select(t.known_from, t.symbol, t.sentiment_score).where(
            t.known_from.between(start, end), t.sentiment_score.is_not(None)
        )
        with self._sessions() as session:
            rows = session.execute(query).all()
        return pd.DataFrame(rows, columns=["known_from", "symbol", "score"])

    def _items(self, query: Any) -> list[NewsItem]:
        with self._sessions() as session:
            rows = session.scalars(query).all()
        return [
            NewsItem(
                uid=r.uid,
                symbol=r.symbol,
                published_at=r.published_at.replace(tzinfo=UTC),  # SQLite drops the zone
                source=r.source,
                category=r.category,
                title=r.title,
                text=r.text,
                url=r.url,
                sentiment=(
                    Sentiment(SentimentLabel(r.sentiment_label), r.sentiment_score)
                    if r.sentiment_label is not None and r.sentiment_score is not None
                    else None
                ),
            )
            for r in rows
        ]

    def latest_known(self) -> date | None:
        with self._sessions() as session:
            return session.scalar(select(func.max(NewsRow.known_from)))


class SqlNewsCheckRepository:
    """`NewsCheckRepository` on SQL; one row per prompt hash."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get(self, key: str) -> NewsCheck | None:
        with self._sessions() as session:
            row = session.scalar(select(NewsCheckRow).where(NewsCheckRow.prompt_hash == key))
            return _check(row) if row is not None else None

    def add(self, check: NewsCheck) -> None:
        values = {
            "prompt_hash": check.prompt_hash,
            "symbol": check.symbol,
            "as_of": check.as_of,
            "model": check.model,
            "verdict": check.verdict.value,
            "red_flags": [f.value for f in check.red_flags],
            "evidence_for": list(check.evidence_for),
            "evidence_against": list(check.evidence_against),
            "confidence": check.confidence,
            "summary": check.summary,
        }
        with self._sessions.begin() as session:
            stmt = sqlite_insert(NewsCheckRow).values(values)
            session.execute(stmt.on_conflict_do_nothing(index_elements=["prompt_hash"]))

    def for_day(self, as_of: date) -> list[NewsCheck]:
        query = select(NewsCheckRow).where(NewsCheckRow.as_of == as_of).order_by(NewsCheckRow.id)
        with self._sessions() as session:
            return [_check(r) for r in session.scalars(query).all()]


def _check(r: NewsCheckRow) -> NewsCheck:
    return NewsCheck(
        symbol=r.symbol,
        as_of=r.as_of,
        verdict=Verdict(r.verdict),
        red_flags=tuple(RedFlag(f) for f in r.red_flags),
        evidence_for=tuple(r.evidence_for),
        evidence_against=tuple(r.evidence_against),
        confidence=r.confidence,
        summary=r.summary,
        model=r.model,
        prompt_hash=r.prompt_hash,
    )


class SqlPickListRepository:
    """`PickListRepository` on SQL: one list per day (a re-run replaces it)."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def save(self, picks: AiPickList) -> None:
        values = {
            "as_of": picks.as_of,
            "regime": picks.regime,
            "model": picks.model,
            "prompt_hash": picks.prompt_hash,
            "picks": [
                {
                    "symbol": p.symbol,
                    "conviction": p.conviction,
                    "reasons_for": list(p.reasons_for),
                    "reasons_against": list(p.reasons_against),
                    "risks": list(p.risks),
                    "summary": p.summary,
                    "advice": _advice_dict(p.advice),
                }
                for p in picks.picks
            ],
        }
        with self._sessions.begin() as session:
            stmt = sqlite_insert(AiPickListRow).values(values)
            update_cols = {k: stmt.excluded[k] for k in values if k != "as_of"}
            session.execute(stmt.on_conflict_do_update(index_elements=["as_of"], set_=update_cols))

    def get(self, as_of: date) -> AiPickList | None:
        with self._sessions() as session:
            row = session.scalar(select(AiPickListRow).where(AiPickListRow.as_of == as_of))
            return _pick_list(row) if row is not None else None

    def all(self) -> list[AiPickList]:
        with self._sessions() as session:
            rows = session.scalars(select(AiPickListRow).order_by(AiPickListRow.as_of)).all()
            return [_pick_list(r) for r in rows]


def _pick_list(r: AiPickListRow) -> AiPickList:
    return AiPickList(
        as_of=r.as_of,
        regime=r.regime,
        picks=tuple(
            AiPick(
                p["symbol"],
                float(p["conviction"]),
                tuple(p["reasons_for"]),
                tuple(p["reasons_against"]),
                tuple(p["risks"]),
                p["summary"],
                _advice_from(p.get("advice")),
            )
            for p in r.picks
        ),
        model=r.model,
        prompt_hash=r.prompt_hash,
    )


def _advice_dict(a: PickAdvice | None) -> dict[str, str] | None:
    if a is None:
        return None
    return {
        "timing": a.timing.value,
        "timing_why": a.timing_why,
        "size": a.size.value,
        "size_why": a.size_why,
        "stop_idea": a.stop_idea,
        "hold_idea": a.hold_idea,
    }


def _advice_from(data: dict[str, str] | None) -> PickAdvice | None:
    if not data:
        return None
    return PickAdvice(
        TimingHint(data["timing"]),
        data["timing_why"],
        SizeHint(data["size"]),
        data["size_why"],
        data["stop_idea"],
        data["hold_idea"],
    )


class SqlPlanRepository:
    """`PlanRepository` on SQL: one plan per day (a re-run replaces it)."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def save(self, plan: AiPlan) -> None:
        values = {
            "as_of": plan.as_of,
            "regime": plan.regime,
            "model": plan.model,
            "prompt_hash": plan.prompt_hash,
            "lines": [
                {
                    "symbol": line.symbol,
                    "entry": line.entry.value,
                    "weight": line.weight,
                    "stop_pct": line.stop_pct,
                    "hold_weeks": line.hold_weeks,
                    "why": line.why,
                }
                for line in plan.lines
            ],
        }
        with self._sessions.begin() as session:
            stmt = sqlite_insert(AiPlanRow).values(values)
            update_cols = {k: stmt.excluded[k] for k in values if k != "as_of"}
            session.execute(stmt.on_conflict_do_update(index_elements=["as_of"], set_=update_cols))

    def get(self, as_of: date) -> AiPlan | None:
        with self._sessions() as session:
            row = session.scalar(select(AiPlanRow).where(AiPlanRow.as_of == as_of))
            return _plan(row) if row is not None else None

    def all(self) -> list[AiPlan]:
        with self._sessions() as session:
            rows = session.scalars(select(AiPlanRow).order_by(AiPlanRow.as_of)).all()
            return [_plan(r) for r in rows]


class SqlSwingPlanRepository:
    """`PlanRepository` for the AI swing lane (ADR 0014): one plan per day."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def save(self, plan: AiPlan) -> None:
        values = {
            "as_of": plan.as_of,
            "regime": plan.regime,
            "model": plan.model,
            "prompt_hash": plan.prompt_hash,
            "lines": [
                {
                    "symbol": line.symbol,
                    "entry": line.entry.value,
                    "weight": line.weight,
                    "stop_pct": line.stop_pct,
                    "hold_weeks": line.hold_weeks,
                    "why": line.why,
                }
                for line in plan.lines
            ],
        }
        with self._sessions.begin() as session:
            stmt = sqlite_insert(AiSwingPlanRow).values(values)
            update_cols = {k: stmt.excluded[k] for k in values if k != "as_of"}
            session.execute(stmt.on_conflict_do_update(index_elements=["as_of"], set_=update_cols))

    def get(self, as_of: date) -> AiPlan | None:
        with self._sessions() as session:
            row = session.scalar(select(AiSwingPlanRow).where(AiSwingPlanRow.as_of == as_of))
            return _plan(row) if row is not None else None

    def all(self) -> list[AiPlan]:
        with self._sessions() as session:
            rows = session.scalars(select(AiSwingPlanRow).order_by(AiSwingPlanRow.as_of)).all()
            return [_plan(r) for r in rows]


class SqlChancePaperRepository:
    """`ChancePaperRepository` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def account(self) -> ChanceAccount | None:
        with self._sessions() as session:
            row = session.scalar(select(ChancePaperAccountRow).limit(1))
            return None if row is None else ChanceAccount(row.started_on, row.capital)

    def open_account(self, started_on: date, capital: Decimal) -> None:
        with self._sessions.begin() as session:
            session.execute(delete(ChancePaperSwitchRow))
            session.execute(delete(ChancePaperAccountRow))
            session.add(ChancePaperAccountRow(id=1, started_on=started_on, capital=capital))

    def set_enabled(self, day: date, enabled: bool) -> None:
        with self._sessions.begin() as session:
            session.add(ChancePaperSwitchRow(day=day, enabled=enabled))

    def switches(self) -> list[tuple[date, bool]]:
        with self._sessions() as session:
            rows = session.scalars(
                select(ChancePaperSwitchRow).order_by(
                    ChancePaperSwitchRow.day, ChancePaperSwitchRow.id
                )
            ).all()
            return [(r.day, r.enabled) for r in rows]


class SqlLiveLedgerRepository:
    """`LiveLedgerRepository` on SQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def fills(self) -> list[LiveFill]:
        with self._sessions() as session:
            rows = session.scalars(
                select(LivePaperFillRow).order_by(LivePaperFillRow.at, LivePaperFillRow.id)
            ).all()
            return [
                LiveFill(
                    r.at if r.at.tzinfo else r.at.replace(tzinfo=UTC),
                    r.lane,
                    r.ref,
                    r.symbol,
                    Side(r.side),
                    r.quantity,
                    r.price,
                    r.costs,
                    r.reason,
                    r.stop_price,
                    r.hold_weeks,
                    r.target_price,
                )
                for r in rows
            ]

    def add(self, fill: LiveFill) -> bool:
        values = {
            "at": fill.at,
            "lane": fill.lane,
            "ref": fill.ref,
            "symbol": fill.symbol,
            "side": fill.side.value,
            "quantity": fill.quantity,
            "price": fill.price,
            "costs": fill.costs,
            "reason": fill.reason,
            "stop_price": fill.stop_price,
            "hold_weeks": fill.hold_weeks,
            "target_price": fill.target_price,
        }
        with self._sessions.begin() as session:
            stmt = (
                sqlite_insert(LivePaperFillRow)
                .values(values)
                .on_conflict_do_nothing()
                .returning(LivePaperFillRow.id)
            )
            return session.execute(stmt).first() is not None


class SqlVetoRepository:
    """`VetoRepository` on SQL: one list per card day (a re-run replaces it)."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def save(self, vetoes: VetoList) -> None:
        values = {
            "as_of": vetoes.as_of,
            "model": vetoes.model,
            "prompt_hash": vetoes.prompt_hash,
            "vetoes": [{"symbol": v.symbol, "reason": v.reason} for v in vetoes.vetoes],
        }
        with self._sessions.begin() as session:
            stmt = sqlite_insert(AiVetoRow).values(values)
            update_cols = {k: stmt.excluded[k] for k in values if k != "as_of"}
            session.execute(stmt.on_conflict_do_update(index_elements=["as_of"], set_=update_cols))

    def get(self, as_of: date) -> VetoList | None:
        with self._sessions() as session:
            row = session.scalar(select(AiVetoRow).where(AiVetoRow.as_of == as_of))
            return _veto_list(row) if row is not None else None

    def all(self) -> list[VetoList]:
        with self._sessions() as session:
            rows = session.scalars(select(AiVetoRow).order_by(AiVetoRow.as_of)).all()
            return [_veto_list(r) for r in rows]


def _veto_list(r: AiVetoRow) -> VetoList:
    return VetoList(
        r.as_of,
        tuple(Veto(x["symbol"], x["reason"]) for x in r.vetoes),
        r.model,
        r.prompt_hash,
    )


def _hold_weeks(line: Mapping[str, Any]) -> int | None:
    """Hold of a saved plan line; older plans (before ADR 0016) held months, capped here."""
    if "hold_weeks" in line:
        return None if line["hold_weeks"] is None else int(line["hold_weeks"])
    months = line.get("hold_months")
    if months is None:
        return None
    log.warning("legacy_hold_months_capped", months=months, weeks=MAX_HOLD_WEEKS)
    return MAX_HOLD_WEEKS


def _plan(r: AiPlanRow | AiSwingPlanRow) -> AiPlan:
    return AiPlan(
        as_of=r.as_of,
        regime=r.regime,
        lines=tuple(
            PlanLine(
                x["symbol"],
                Entry(x["entry"]),
                float(x["weight"]),
                x["stop_pct"],
                _hold_weeks(x),
                x["why"],
            )
            for x in r.lines
        ),
        model=r.model,
        prompt_hash=r.prompt_hash,
    )
