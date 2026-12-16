"""SQLAlchemy table models. Rows are storage only; convert to domain objects in repositories.

Money columns use Numeric(14, 2). Prices for indicators use Float. Timestamps are UTC.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Money = Numeric(14, 2)
Ticker = String(32)


# Named constraints, so later migrations can alter them (SQLite batch mode needs names).
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {dict[str, Any]: JSON, list[str]: JSON}  # noqa: RUF012


class SymbolRow(Base):
    __tablename__ = "symbols"

    ticker: Mapped[str] = mapped_column(Ticker, primary_key=True)
    isin: Mapped[str | None] = mapped_column(String(12), index=True)
    name: Mapped[str | None] = mapped_column(String(200))
    sector: Mapped[str | None] = mapped_column(String(100))
    listed_on: Mapped[date | None] = mapped_column(Date)
    delisted_on: Mapped[date | None] = mapped_column(Date)


class PriceDailyRow(Base):
    """Raw (unadjusted) daily bhavcopy prices. `adj_factor` turns them into adjusted prices."""

    __tablename__ = "prices_daily"

    symbol: Mapped[str] = mapped_column(Ticker, primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(BigInteger)
    turnover: Mapped[float | None] = mapped_column(Float)
    adj_factor: Mapped[float] = mapped_column(Float, default=1.0)
    source: Mapped[str] = mapped_column(String(16), default="nse")


class UniverseRow(Base):
    """Point-in-time universe members per day (domain.market.universe)."""

    __tablename__ = "universe_daily"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    symbol: Mapped[str] = mapped_column(Ticker, primary_key=True)
    avg_turnover: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)


class DealRow(Base):
    """Bulk and block deals (collected daily; no history)."""

    __tablename__ = "deals"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    symbol: Mapped[str] = mapped_column(Ticker, primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    client: Mapped[str] = mapped_column(String(200), primary_key=True)
    side: Mapped[str] = mapped_column(String(4), primary_key=True)
    quantity: Mapped[int] = mapped_column(BigInteger)
    price: Mapped[float] = mapped_column(Float)


class PaperAccountRow(Base):
    """The paper-trading account (one row)."""

    __tablename__ = "paper_account"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_on: Mapped[date] = mapped_column(Date)
    capital: Mapped[Decimal] = mapped_column(Money)
    cash: Mapped[Decimal] = mapped_column(Money)


class PaperPositionRow(Base):
    __tablename__ = "paper_positions"

    symbol: Mapped[str] = mapped_column(Ticker, primary_key=True)
    quantity: Mapped[int] = mapped_column(Integer)
    entry_date: Mapped[date] = mapped_column(Date)
    entry_price: Mapped[Decimal] = mapped_column(Money)


class PaperFillRow(Base):
    """Every paper buy and sell (the paper trade history)."""

    __tablename__ = "paper_fills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fill_date: Mapped[date] = mapped_column(Date, index=True)
    card_date: Mapped[date] = mapped_column(Date)
    symbol: Mapped[str] = mapped_column(Ticker)
    side: Mapped[str] = mapped_column(String(4))  # buy | sell
    quantity: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Money)
    costs: Mapped[Decimal] = mapped_column(Money)


class RebalanceCardRow(Base):
    """Monthly cards: pending until filled at the next open."""

    __tablename__ = "rebalance_cards"

    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    status: Mapped[str] = mapped_column(String(16))  # pending | filled
    filled_on: Mapped[date | None] = mapped_column(Date)
    card: Mapped[dict[str, Any]]


class PaperEquityRow(Base):
    """Daily paper equity snapshot (Gate C equity curve)."""

    __tablename__ = "paper_equity"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    equity: Mapped[Decimal] = mapped_column(Money)
    cash: Mapped[Decimal] = mapped_column(Money)


class FillRow(Base):
    """Journal: fills the user actually made in the broker app (paper or real)."""

    __tablename__ = "fills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fill_date: Mapped[date] = mapped_column(Date, index=True)
    symbol: Mapped[str] = mapped_column(Ticker)
    side: Mapped[str] = mapped_column(String(4))  # buy | sell
    quantity: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Money)
    card_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)


class AlertSentRow(Base):
    """Alerts already sent (repeat suppression and the dashboard list)."""

    __tablename__ = "alerts_sent"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(32))
    symbol: Mapped[str | None] = mapped_column(Ticker)
    urgency: Mapped[int] = mapped_column(Integer)
    level: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class FnoBanRow(Base):
    """Stocks in the F&O ban period per trade date."""

    __tablename__ = "fno_ban"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    symbol: Mapped[str] = mapped_column(Ticker, primary_key=True)


class SurveillanceRow(Base):
    """ASM/GSM lists as seen on `as_of` (collected daily; no history exists)."""

    __tablename__ = "surveillance"

    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    symbol: Mapped[str] = mapped_column(Ticker, primary_key=True)
    measure: Mapped[str] = mapped_column(String(64), primary_key=True)


class SurveillanceSnapshotRow(Base):
    """Days a surveillance snapshot was taken (an empty list is still a snapshot)."""

    __tablename__ = "surveillance_snapshots"

    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    entries: Mapped[int] = mapped_column(Integer)


class CorpActionRow(Base):
    __tablename__ = "corp_actions"
    __table_args__ = (UniqueConstraint("symbol", "ex_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(Ticker, index=True)
    ex_date: Mapped[date] = mapped_column(Date)
    action_type: Mapped[str] = mapped_column(String(16))  # split | bonus
    ratio: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(16))  # yfinance | manual
    amount: Mapped[float | None] = mapped_column(Float)
    raw_text: Mapped[str | None] = mapped_column(Text)


class IndexDailyRow(Base):
    __tablename__ = "index_daily"

    index_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)


class FiiDiiRow(Base):
    __tablename__ = "fii_dii"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    category: Mapped[str] = mapped_column(String(8), primary_key=True)  # FII | DII
    buy_value: Mapped[float] = mapped_column(Float)
    sell_value: Mapped[float] = mapped_column(Float)
    net_value: Mapped[float] = mapped_column(Float)


class DeliveryRow(Base):
    __tablename__ = "delivery"

    symbol: Mapped[str] = mapped_column(Ticker, primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    traded_qty: Mapped[int] = mapped_column(BigInteger)
    deliverable_qty: Mapped[int] = mapped_column(BigInteger)
    delivery_pct: Mapped[float] = mapped_column(Float)


class EventRow(Base):
    """Corporate events. `known_from` = announcement date (point-in-time)."""

    __tablename__ = "events"
    __table_args__ = (UniqueConstraint("symbol", "event_date", "event_type"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(Ticker, index=True)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    event_type: Mapped[str] = mapped_column(String(32))  # results | board_meeting | ex_date
    known_from: Mapped[date] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16))


class FundamentalsRow(Base):
    """Dated fundamentals snapshots: what the source showed on `as_of` (point-in-time)."""

    __tablename__ = "fundamentals"

    symbol: Mapped[str] = mapped_column(Ticker, primary_key=True)
    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    roe_pct: Mapped[float | None] = mapped_column(Float)
    debt_to_equity: Mapped[float | None] = mapped_column(Float)
    sales_growth_pct: Mapped[float | None] = mapped_column(Float)
    profit_growth_pct: Mapped[float | None] = mapped_column(Float)
    promoter_pledge_pct: Mapped[float | None] = mapped_column(Float)
    sector: Mapped[str | None] = mapped_column(String(100))
    industry: Mapped[str | None] = mapped_column(String(100))


class NewsRow(Base):
    """Company news and filings (Phase 2 AI plan, section 1). Point-in-time via `known_from`."""

    __tablename__ = "news"
    __table_args__ = (Index("ix_news_symbol_known_from", "symbol", "known_from"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    uid: Mapped[str] = mapped_column(String(48), unique=True)
    symbol: Mapped[str] = mapped_column(Ticker)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    known_from: Mapped[date] = mapped_column(Date, index=True)
    source: Mapped[str] = mapped_column(String(16))
    category: Mapped[str] = mapped_column(String(160))
    title: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    sentiment_label: Mapped[str | None] = mapped_column(String(8))  # FinBERT, Phase 2 step 3
    sentiment_score: Mapped[float | None] = mapped_column(Float)


class NewsCheckRow(Base):
    """LLM news checks on card buys (Phase 2 step 6, shadow mode)."""

    __tablename__ = "news_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prompt_hash: Mapped[str] = mapped_column(String(32), unique=True)
    symbol: Mapped[str] = mapped_column(Ticker, index=True)
    as_of: Mapped[date] = mapped_column(Date, index=True)
    model: Mapped[str] = mapped_column(String(64))
    verdict: Mapped[str] = mapped_column(String(12))
    red_flags: Mapped[list[str]] = mapped_column(JSON)
    evidence_for: Mapped[list[str]] = mapped_column(JSON)
    evidence_against: Mapped[list[str]] = mapped_column(JSON)
    confidence: Mapped[float] = mapped_column(Float)
    summary: Mapped[str] = mapped_column(Text)


class AiPickListRow(Base):
    """Monthly AI pick lists (ADR 0008): untested, tracked on paper."""

    __tablename__ = "ai_pick_lists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    as_of: Mapped[date] = mapped_column(Date, unique=True)
    regime: Mapped[str | None] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(64))
    prompt_hash: Mapped[str] = mapped_column(String(32))
    picks: Mapped[list[dict[str, Any]]] = mapped_column(JSON)


class AiPlanRow(Base):
    """Monthly AI full plans (ADR 0009 option C): untested, tracked on paper."""

    __tablename__ = "ai_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    as_of: Mapped[date] = mapped_column(Date, unique=True)
    regime: Mapped[str | None] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(64))
    prompt_hash: Mapped[str] = mapped_column(String(32))
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSON)


class AiSwingPlanRow(Base):
    """AI swing plans asked on any day (ADR 0014): untested, tracked on paper."""

    __tablename__ = "ai_swing_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    as_of: Mapped[date] = mapped_column(Date, unique=True)
    regime: Mapped[str | None] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(64))
    prompt_hash: Mapped[str] = mapped_column(String(32))
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSON)


class LivePaperFillRow(Base):
    """Live paper buys and sells (ADR 0015), tagged by lane. One fill per lane/day/stock/side."""

    __tablename__ = "live_paper_fills"
    __table_args__ = (UniqueConstraint("lane", "ref", "symbol", "side"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    lane: Mapped[str] = mapped_column(String(24))
    ref: Mapped[date] = mapped_column(Date)
    symbol: Mapped[str] = mapped_column(Ticker)
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Money)
    costs: Mapped[Decimal] = mapped_column(Money)
    reason: Mapped[str] = mapped_column(String(8))
    stop_price: Mapped[Decimal | None] = mapped_column(Money)
    hold_weeks: Mapped[int | None] = mapped_column(Integer)
    target_price: Mapped[Decimal | None] = mapped_column(Money)


class AiVetoRow(Base):
    """AI veto lists (ADR 0013): the model may only mark card stocks "skip"."""

    __tablename__ = "ai_vetoes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    as_of: Mapped[date] = mapped_column(Date, unique=True)
    model: Mapped[str] = mapped_column(String(64))
    prompt_hash: Mapped[str] = mapped_column(String(32))
    vetoes: Mapped[list[dict[str, Any]]] = mapped_column(JSON)


class ChancePaperAccountRow(Base):
    """The v3 paper account (ADR 0011): one row; positions are replayed from the rules."""

    __tablename__ = "chance_paper_account"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_on: Mapped[date] = mapped_column(Date)
    capital: Mapped[Decimal] = mapped_column(Money)


class ChancePaperSwitchRow(Base):
    """Start/Stop switch events of the v3 paper lane (stop blocks new buys only)."""

    __tablename__ = "chance_paper_switch"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean)


class SignalRow(Base):
    __tablename__ = "signals"
    __table_args__ = (UniqueConstraint("symbol", "as_of", "setup"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(Ticker)
    as_of: Mapped[date] = mapped_column(Date, index=True)
    setup: Mapped[str] = mapped_column(String(32))
    regime: Mapped[str] = mapped_column(String(16))
    close: Mapped[float] = mapped_column(Float)
    score: Mapped[float] = mapped_column(Float)
    features: Mapped[dict[str, Any]]


class TradeCardRow(Base):
    __tablename__ = "trade_cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    signal_id: Mapped[int | None] = mapped_column(ForeignKey("signals.id"))
    symbol: Mapped[str] = mapped_column(Ticker)
    as_of: Mapped[date] = mapped_column(Date, index=True)
    setup: Mapped[str] = mapped_column(String(32))
    score: Mapped[float] = mapped_column(Float)
    entry_low: Mapped[Decimal] = mapped_column(Money)
    entry_high: Mapped[Decimal] = mapped_column(Money)
    skip_above: Mapped[Decimal] = mapped_column(Money)
    stop_loss: Mapped[Decimal] = mapped_column(Money)
    target: Mapped[Decimal] = mapped_column(Money)
    quantity: Mapped[int] = mapped_column(Integer)
    hold_min_days: Mapped[int] = mapped_column(Integer)
    hold_max_days: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text, default="")
    risks: Mapped[list[str]]


class TradeRow(Base):
    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trade_card_id: Mapped[int | None] = mapped_column(ForeignKey("trade_cards.id"))
    symbol: Mapped[str] = mapped_column(Ticker, index=True)
    setup: Mapped[str] = mapped_column(String(32))
    entry_date: Mapped[date] = mapped_column(Date)
    entry_price: Mapped[Decimal] = mapped_column(Money)
    quantity: Mapped[int] = mapped_column(Integer)
    stop_loss: Mapped[Decimal] = mapped_column(Money)
    target: Mapped[Decimal] = mapped_column(Money)
    exit_date: Mapped[date | None] = mapped_column(Date)
    exit_price: Mapped[Decimal | None] = mapped_column(Money)
    exit_reason: Mapped[str | None] = mapped_column(String(16))
    costs: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    tags: Mapped[list[str]]
    notes: Mapped[str | None] = mapped_column(Text)


class JobRunRow(Base):
    __tablename__ = "job_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_name: Mapped[str] = mapped_column(String(64), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))  # running | ok | failed
    error: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]]
