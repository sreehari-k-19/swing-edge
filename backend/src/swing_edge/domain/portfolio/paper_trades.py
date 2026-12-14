"""Paper trade history: every fill, and buys paired with sells into readable trades. Pure.

Pairing is first-in, first-out per stock. Costs follow the shares: a part-sell takes its
share of the buy's costs, the rest stays with the open lot.
"""

from collections import defaultdict, deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True, slots=True)
class PaperFill:
    fill_date: date
    card_date: date
    symbol: str
    side: Side
    quantity: int
    price: Decimal
    costs: Decimal  # brokerage, STT, charges for this fill

    @property
    def value(self) -> Decimal:
        return self.price * self.quantity


@dataclass(frozen=True, slots=True)
class OpenLot:
    symbol: str
    quantity: int
    buy_date: date
    buy_price: Decimal
    costs: Decimal  # buy costs still carried by these shares


@dataclass(frozen=True, slots=True)
class ClosedTrade:
    symbol: str
    quantity: int
    buy_date: date
    buy_price: Decimal
    sell_date: date
    sell_price: Decimal
    costs: Decimal  # buy + sell costs for these shares

    @property
    def days_held(self) -> int:
        return (self.sell_date - self.buy_date).days

    @property
    def gross_pnl(self) -> Decimal:
        return (self.sell_price - self.buy_price) * self.quantity

    @property
    def pnl(self) -> Decimal:
        return self.gross_pnl - self.costs

    @property
    def pnl_pct(self) -> float:
        cost_basis = self.buy_price * self.quantity
        return float(self.pnl / cost_basis) if cost_basis else 0.0

    @property
    def won(self) -> bool:
        return self.pnl > 0


@dataclass(frozen=True, slots=True)
class TradeSummary:
    trades: int
    wins: int
    losses: int
    realised_pnl: Decimal
    costs: Decimal
    best: ClosedTrade | None
    worst: ClosedTrade | None

    @property
    def win_rate(self) -> float | None:
        return self.wins / self.trades if self.trades else None


def _share(costs: Decimal, part: int, whole: int) -> Decimal:
    return (costs * part / whole).quantize(Decimal("0.01")) if whole else Decimal(0)


def round_trips(fills: Iterable[PaperFill]) -> tuple[list[ClosedTrade], list[OpenLot]]:
    """Pair sells with earlier buys (FIFO): closed trades, and the lots still held."""
    lots: dict[str, deque[OpenLot]] = defaultdict(deque)
    closed: list[ClosedTrade] = []
    for f in sorted(fills, key=lambda x: (x.fill_date, x.side is Side.BUY)):  # sells first
        if f.side is Side.BUY:
            lots[f.symbol].append(OpenLot(f.symbol, f.quantity, f.fill_date, f.price, f.costs))
        else:
            closed += _close(lots[f.symbol], f)
    held = [lot for queue in lots.values() for lot in queue]
    return closed, sorted(held, key=lambda lot: (lot.buy_date, lot.symbol))


def _close(queue: deque[OpenLot], sale: PaperFill) -> list[ClosedTrade]:
    left, out = sale.quantity, []
    while left:
        if not queue:
            raise ValueError(f"sell of {sale.quantity} {sale.symbol} without enough bought")
        lot = queue[0]
        qty = min(left, lot.quantity)
        buy_costs = _share(lot.costs, qty, lot.quantity)
        sell_costs = _share(sale.costs, qty, sale.quantity)
        out.append(
            ClosedTrade(
                sale.symbol,
                qty,
                lot.buy_date,
                lot.buy_price,
                sale.fill_date,
                sale.price,
                buy_costs + sell_costs,
            )
        )
        if qty == lot.quantity:
            queue.popleft()
        else:
            queue[0] = replace(lot, quantity=lot.quantity - qty, costs=lot.costs - buy_costs)
        left -= qty
    return out


def open_lot_pnl(lot: OpenLot, last_price: Decimal) -> tuple[Decimal, float]:
    """Unrealised P&L of a held lot at `last_price`, after its buy costs (sell costs not yet)."""
    basis = lot.buy_price * lot.quantity
    pnl = (last_price - lot.buy_price) * lot.quantity - lot.costs
    return pnl, float(pnl / basis) if basis else 0.0


def trade_summary(closed: Sequence[ClosedTrade]) -> TradeSummary:
    """Counts, win rate, realised P&L and the best and worst closed trades."""
    wins = sum(t.won for t in closed)
    return TradeSummary(
        trades=len(closed),
        wins=wins,
        losses=len(closed) - wins,
        realised_pnl=sum((t.pnl for t in closed), Decimal(0)),
        costs=sum((t.costs for t in closed), Decimal(0)),
        best=max(closed, key=lambda t: t.pnl, default=None),
        worst=min(closed, key=lambda t: t.pnl, default=None),
    )


def fill_gap(card_price: Decimal, fill_price: Decimal) -> float | None:
    """Fill price vs card price (last close), e.g. +0.012 = filled 1.2% higher."""
    return float(fill_price / card_price - 1) if card_price > 0 else None
