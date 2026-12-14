"""Use case: the paper trade book (holdings with P&L, closed trades, fill log) for the dashboard."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from swing_edge.application.ports.repositories import PaperRepository, PriceRepository
from swing_edge.core.log import get_logger
from swing_edge.domain.portfolio.paper_trades import (
    ClosedTrade,
    OpenLot,
    PaperFill,
    TradeSummary,
    open_lot_pnl,
    round_trips,
    trade_summary,
)
from swing_edge.domain.risk.money import to_decimal

log = get_logger(__name__)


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
    weight: float  # share of equity
    days_held: int


@dataclass(frozen=True, slots=True)
class PaperBook:
    as_of: date
    capital: Decimal
    cash: Decimal
    equity: Decimal
    holdings: tuple[Holding, ...]
    unrealised_pnl: Decimal
    closed: tuple[ClosedTrade, ...]  # newest sell first
    summary: TradeSummary
    fills: tuple[PaperFill, ...]  # newest first


def paper_book(paper: PaperRepository, prices: PriceRepository) -> PaperBook | None:
    """Everything the dashboard shows about paper trades, at the latest close."""
    account, day = paper.account(), prices.latest_trade_date()
    if account is None or day is None:
        return None
    fills = paper.fills()
    closed, lots = round_trips(fills)
    closes = prices.closes_on(day)
    values = [(lot, _last(lot, closes)) for lot in lots]
    equity = account.cash + sum((last * lot.quantity for lot, last in values), Decimal(0))
    holdings = tuple(_holding(lot, last, equity, day) for lot, last in values)
    return PaperBook(
        as_of=day,
        capital=account.capital,
        cash=account.cash,
        equity=equity,
        holdings=tuple(sorted(holdings, key=lambda h: h.value, reverse=True)),
        unrealised_pnl=sum((h.pnl for h in holdings), Decimal(0)),
        closed=tuple(sorted(closed, key=lambda t: (t.sell_date, t.symbol), reverse=True)),
        summary=trade_summary(closed),
        fills=tuple(reversed(fills)),
    )


def _last(lot: OpenLot, closes: dict[str, float]) -> Decimal:
    if lot.symbol in closes:
        return to_decimal(closes[lot.symbol])
    log.warning("paper_book_no_close", symbol=lot.symbol, fallback="buy price")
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
