"""Use cases: the trade book (budget, holdings with P&L, closed trades, fills) for paper and real.

Paper uses the paper account's own fills and costs. Real uses the fills you logged
(`journal add`) with costs estimated by the cost model until the broker file gives them.
One pairing rule for both: `domain/portfolio/paper_trades.round_trips`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from swing_edge.application.ports.repositories import (
    JournalRepository,
    PaperRepository,
    PriceRepository,
)
from swing_edge.core.errors import InvalidModelError
from swing_edge.core.log import get_logger
from swing_edge.domain.journal.fills import Fill
from swing_edge.domain.portfolio.paper_trades import (
    ClosedTrade,
    OpenLot,
    PaperFill,
    Side,
    TradeSummary,
    open_lot_pnl,
    round_trips,
    trade_summary,
)
from swing_edge.domain.risk.costs import CostModel, side_costs
from swing_edge.domain.risk.money import to_decimal

log = get_logger(__name__)


class BookKind(StrEnum):
    PAPER = "paper"
    REAL = "real"


@dataclass(frozen=True, slots=True)
class Holding:
    symbol: str
    quantity: int
    buy_date: date
    buy_price: Decimal
    last_price: Decimal
    value: Decimal
    pnl: Decimal  # after buy costs
    pnl_pct: float
    weight: float  # share of total value (or of invested money when cash is unknown)
    days_held: int


@dataclass(frozen=True, slots=True)
class TradeBook:
    kind: BookKind
    as_of: date
    budget: Decimal | None  # None: real budget not set
    cash: Decimal | None
    invested: Decimal  # value of holdings at the latest close
    equity: Decimal  # cash + invested (invested alone when cash is unknown)
    holdings: tuple[Holding, ...]
    unrealised_pnl: Decimal
    closed: tuple[ClosedTrade, ...]  # newest sell first
    summary: TradeSummary
    fills: tuple[PaperFill, ...]  # newest first
    costs_estimated: bool

    @property
    def used_pct(self) -> float | None:
        """Share of the budget now in stocks."""
        return float(self.invested / self.budget) if self.budget else None

    @property
    def return_pct(self) -> float | None:
        return (
            float(self.equity / self.budget - 1) if self.budget and self.cash is not None else None
        )

    @property
    def total_pnl(self) -> Decimal:
        return self.summary.realised_pnl + self.unrealised_pnl


def paper_book(paper: PaperRepository, prices: PriceRepository) -> TradeBook | None:
    """The paper account's book at the latest close."""
    account, day = paper.account(), prices.latest_trade_date()
    if account is None or day is None:
        return None
    return build_book(
        BookKind.PAPER,
        day,
        paper.fills(),
        budget=account.capital,
        cash=account.cash,
        prices=prices,
        estimated=False,
    )


def real_book(
    journal: JournalRepository, prices: PriceRepository, budget: Decimal | None, costs: CostModel
) -> TradeBook | None:
    """Your logged real fills, costs estimated; cash = budget - money spent + money received."""
    day = prices.latest_trade_date()
    if day is None:
        return None
    fills = [_estimated(f, costs) for f in journal.fills()]
    cash = None if budget is None else budget + sum((_cash_flow(f) for f in fills), Decimal(0))
    return build_book(
        BookKind.REAL, day, fills, budget=budget, cash=cash, prices=prices, estimated=True
    )


def build_book(
    kind: BookKind,
    day: date,
    fills: Sequence[PaperFill],
    *,
    budget: Decimal | None,
    cash: Decimal | None,
    prices: PriceRepository,
    estimated: bool,
) -> TradeBook:
    """Pair the fills and value what is held at `day`'s close."""
    try:
        closed, lots = round_trips(fills)
    except ValueError as exc:
        raise InvalidModelError(f"{kind.value} fills do not add up: {exc}") from exc
    closes = prices.closes_on(day)
    values = [(lot, _last(lot, closes)) for lot in lots]
    invested = sum((last * lot.quantity for lot, last in values), Decimal(0))
    equity = invested + (cash or Decimal(0))
    holdings = tuple(_holding(lot, last, equity, day) for lot, last in values)
    return TradeBook(
        kind=kind,
        as_of=day,
        budget=budget,
        cash=cash,
        invested=invested,
        equity=equity,
        holdings=tuple(sorted(holdings, key=lambda h: h.value, reverse=True)),
        unrealised_pnl=sum((h.pnl for h in holdings), Decimal(0)),
        closed=tuple(sorted(closed, key=lambda t: (t.sell_date, t.symbol), reverse=True)),
        summary=trade_summary(closed),
        fills=tuple(reversed(fills)),
        costs_estimated=estimated,
    )


def _estimated(fill: Fill, costs: CostModel) -> PaperFill:
    side = Side(fill.side)
    cost = side_costs(fill.price, fill.quantity, costs, buy=side is Side.BUY)
    card = fill.card_date or fill.fill_date
    return PaperFill(fill.fill_date, card, fill.symbol, side, fill.quantity, fill.price, cost)


def _cash_flow(f: PaperFill) -> Decimal:
    return f.value - f.costs if f.side is Side.SELL else -(f.value + f.costs)


def _last(lot: OpenLot, closes: dict[str, float]) -> Decimal:
    if lot.symbol in closes:
        return to_decimal(closes[lot.symbol])
    log.warning("trade_book_no_close", symbol=lot.symbol, fallback="buy price")
    return lot.buy_price


def _holding(lot: OpenLot, last: Decimal, equity: Decimal, day: date) -> Holding:
    pnl, pct = open_lot_pnl(lot, last)
    value = last * lot.quantity
    return Holding(
        symbol=lot.symbol,
        quantity=lot.quantity,
        buy_date=lot.buy_date,
        buy_price=lot.buy_price,
        last_price=last,
        value=value,
        pnl=pnl,
        pnl_pct=pct,
        weight=float(value / equity) if equity else 0.0,
        days_held=(day - lot.buy_date).days,
    )
