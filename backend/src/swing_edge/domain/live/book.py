"""Live paper ledger maths (ADR 0015): cash, open positions and closed trades from fills."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from swing_edge.domain.portfolio.paper_trades import Side


@dataclass(frozen=True, slots=True)
class LiveFill:
    at: datetime  # UTC
    lane: str
    ref: date  # card date or plan day this fill belongs to
    symbol: str
    side: Side
    quantity: int
    price: Decimal
    costs: Decimal
    reason: str  # card | plan | stop | hold
    stop_price: Decimal | None = None
    hold_weeks: int | None = None
    target_price: Decimal | None = None  # profit target by formula (ADR 0016)

    @property
    def day(self) -> date:
        return self.at.date()


@dataclass(frozen=True, slots=True)
class LivePosition:
    symbol: str
    quantity: int
    entry_price: Decimal
    entry_day: date
    stop_price: Decimal | None
    hold_weeks: int | None
    entry_at: datetime | None = None  # UTC time of the fill
    target_price: Decimal | None = None


@dataclass(frozen=True, slots=True)
class LiveTrade:
    symbol: str
    entry_day: date
    exit_day: date
    pnl_pct: float  # after costs
    reason: str
    quantity: int = 0
    entry_price: Decimal = Decimal(0)
    exit_price: Decimal = Decimal(0)
    entry_at: datetime | None = None  # UTC times of the two fills
    exit_at: datetime | None = None
    pnl: Decimal = Decimal(0)  # rupees, after buy and sell costs


def cash(fills: Sequence[LiveFill], lane: str, capital: Decimal) -> Decimal:
    out = capital
    for f in fills:
        if f.lane != lane:
            continue
        value = f.price * f.quantity
        out += (value if f.side is Side.SELL else -value) - f.costs
    return out


def open_positions(fills: Sequence[LiveFill], lane: str) -> dict[str, LivePosition]:
    """One lot per stock: a buy opens it, the matching sell closes it whole."""
    held: dict[str, LivePosition] = {}
    for f in sorted((f for f in fills if f.lane == lane), key=lambda x: x.at):
        if f.side is Side.BUY:
            held[f.symbol] = LivePosition(
                f.symbol,
                f.quantity,
                f.price,
                f.day,
                f.stop_price,
                f.hold_weeks,
                f.at,
                f.target_price,
            )
        else:
            held.pop(f.symbol, None)
    return held


def closed_trades(fills: Sequence[LiveFill], lane: str) -> list[LiveTrade]:
    opened: dict[str, LiveFill] = {}
    trades: list[LiveTrade] = []
    for f in sorted((f for f in fills if f.lane == lane), key=lambda x: x.at):
        if f.side is Side.BUY:
            opened[f.symbol] = f
            continue
        buy = opened.pop(f.symbol, None)
        if buy is None:
            continue
        cost = buy.price * buy.quantity + buy.costs
        proceeds = f.price * f.quantity - f.costs
        pnl_pct = float(proceeds / cost - 1)
        trades.append(
            LiveTrade(
                f.symbol,
                buy.day,
                f.day,
                pnl_pct,
                f.reason,
                buy.quantity,
                buy.price,
                f.price,
                buy.at,
                f.at,
                proceeds - cost,
            )
        )
    return trades


def stopped_recently(
    fills: Sequence[LiveFill], lane: str, symbol: str, day: date, days: int
) -> bool:
    """True when `symbol` was stopped out of this lane less than `days` days before `day`."""
    return any(
        f.lane == lane and f.symbol == symbol and f.reason == "stop" and (day - f.day).days < days
        for f in fills
    )
