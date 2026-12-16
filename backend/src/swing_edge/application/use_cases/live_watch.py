"""Use case: one live paper tick (ADR 0015). Paper only; orders are never placed.

Reads live prices, then fills the waiting v2 card and the latest AI swing plan at the live
price, and exits swing positions on a stop hit, a profit target hit or when the hold is over.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal

from swing_edge.application.ports.market_data import LivePriceSource
from swing_edge.application.ports.models import PlanRepository
from swing_edge.application.ports.repositories import LiveLedgerRepository, PaperRepository
from swing_edge.domain.ai.plan import AiPlan, stop_price, target_price
from swing_edge.domain.ai.plan_sim import hold_over
from swing_edge.domain.live.book import LiveFill, cash, open_positions, stopped_recently
from swing_edge.domain.live.rules import (
    COOLDOWN_DAYS,
    LIVE_CAPITAL,
    MAX_OPEN_SWING,
    SWING_LANE,
    V2_LANE,
    live_buy_ok,
    looks_closed,
    market_hours,
    stop_hit,
    target_hit,
)
from swing_edge.domain.portfolio.paper_trades import Side
from swing_edge.domain.portfolio.rebalance import RebalanceCard, buy_quantity
from swing_edge.domain.risk.costs import CostModel, side_costs


@dataclass(frozen=True, slots=True)
class LiveTick:
    fills: tuple[LiveFill, ...] = ()
    prices: Mapping[str, Decimal] = field(default_factory=dict)
    note: str = ""


def watchlist(
    card: RebalanceCard | None, plan: AiPlan | None, ledger: LiveLedgerRepository
) -> list[str]:
    """Stocks worth a live price: waiting card lines, plan buys and everything held live."""
    symbols: set[str] = set()
    if card is not None:
        symbols |= {c.symbol for c in (*card.buys, *card.sells)}
    if plan is not None:
        symbols |= {line.symbol for line in plan.buys}
    fills = ledger.fills()
    for lane in (V2_LANE, SWING_LANE):
        symbols |= set(open_positions(fills, lane))
    return sorted(symbols)


def live_tick(
    now_ist: datetime,
    *,
    paper: PaperRepository,
    swing: PlanRepository,
    ledger: LiveLedgerRepository,
    live: LivePriceSource,
    last_closes: Mapping[str, Decimal],
    latest_day: date | None,
    costs: CostModel,
) -> LiveTick:
    """Fetch live prices and make the paper fills that are due. Raises `DataSourceError`."""
    if not market_hours(now_ist):
        return LiveTick(note="market closed")
    plans = swing.all()
    plan = plans[-1] if plans and plans[-1].as_of == latest_day else None
    card = paper.pending_card()
    symbols = watchlist(card, plan, ledger)
    if not symbols:
        return LiveTick(note="nothing to watch (no waiting card, plan or live position)")
    prices = live.last_prices(symbols)
    if not prices:
        return LiveTick(note="the price source returned no prices")
    if looks_closed(prices, last_closes):
        return LiveTick(prices=prices, note="prices equal the last close: market looks closed")
    done: list[LiveFill] = []
    at = now_ist.astimezone(UTC)  # stored in UTC; market hours keep it on the IST date
    if card is not None:
        done += _v2_fills(at, card, ledger, prices, costs)
    if plan is not None:
        done += _swing_entries(at, plan, ledger, prices, costs)
    done += _swing_exits(at, ledger, prices, costs)
    saved = tuple(f for f in done if ledger.add(f))
    return LiveTick(saved, prices, f"{len(saved)} paper fills")


def _book_value(
    fills: list[LiveFill], lane: str, prices: Mapping[str, Decimal]
) -> tuple[Decimal, Decimal]:
    """(cash, equity) of a lane, open positions marked at the live price (entry if none)."""
    c = cash(fills, lane, LIVE_CAPITAL)
    held = open_positions(fills, lane)
    return c, c + sum(
        (prices.get(s, p.entry_price) * p.quantity for s, p in held.items()), Decimal(0)
    )


def _v2_fills(
    at: datetime,
    card: RebalanceCard,
    ledger: LiveLedgerRepository,
    prices: Mapping[str, Decimal],
    costs: CostModel,
) -> list[LiveFill]:
    fills = ledger.fills()
    held = open_positions(fills, V2_LANE)
    out: list[LiveFill] = []
    money = cash(fills, V2_LANE, LIVE_CAPITAL)
    for line in card.sells:
        pos, price = held.get(line.symbol), prices.get(line.symbol)
        if pos is None or price is None:
            continue
        fee = side_costs(price, pos.quantity, costs, buy=False)
        out.append(
            LiveFill(
                at, V2_LANE, card.as_of, line.symbol, Side.SELL, pos.quantity, price, fee, "card"
            )
        )
        money += price * pos.quantity - fee
    slot = LIVE_CAPITAL / max(len(card.buys), 1)
    for line in card.buys:
        price = prices.get(line.symbol)
        if price is None or line.symbol in held or not live_buy_ok(line.ref_price, price):
            continue
        qty = min(line.quantity, buy_quantity(slot * 2, money, price, costs))
        if qty <= 0:
            continue
        fee = side_costs(price, qty, costs, buy=True)
        out.append(
            LiveFill(at, V2_LANE, card.as_of, line.symbol, Side.BUY, qty, price, fee, "card")
        )
        money -= price * qty + fee
    return out


def _swing_entries(
    at: datetime,
    plan: AiPlan,
    ledger: LiveLedgerRepository,
    prices: Mapping[str, Decimal],
    costs: CostModel,
) -> list[LiveFill]:
    fills = ledger.fills()
    held = open_positions(fills, SWING_LANE)
    money, equity = _book_value(fills, SWING_LANE, prices)
    out: list[LiveFill] = []
    day = at.date()
    for line in plan.buys:
        price = prices.get(line.symbol)
        blocked = len(held) + len(out) >= MAX_OPEN_SWING or line.symbol in held
        if price is None or price <= 0 or blocked:
            continue
        if stopped_recently(fills, SWING_LANE, line.symbol, day, COOLDOWN_DAYS):
            continue
        qty = buy_quantity(equity * Decimal(str(line.weight)), money, price, costs)
        if qty <= 0:
            continue
        fee = side_costs(price, qty, costs, buy=True)
        stop = stop_price(price, line.stop_pct or 0.0)
        target = target_price(price, line.stop_pct or 0.0)
        out.append(
            LiveFill(
                at,
                SWING_LANE,
                plan.as_of,
                line.symbol,
                Side.BUY,
                qty,
                price,
                fee,
                "plan",
                stop,
                line.hold_weeks,
                target,
            )
        )
        money -= price * qty + fee
    return out


def _swing_exits(
    at: datetime,
    ledger: LiveLedgerRepository,
    prices: Mapping[str, Decimal],
    costs: CostModel,
) -> list[LiveFill]:
    out: list[LiveFill] = []
    for symbol, pos in open_positions(ledger.fills(), SWING_LANE).items():
        price = prices.get(symbol)
        if price is None:
            continue
        reason = "stop" if stop_hit(pos.stop_price, price) else None
        if reason is None and target_hit(pos.target_price, price):
            reason = "target"
        if (
            reason is None
            and pos.hold_weeks
            and hold_over(pos.entry_day, at.date(), pos.hold_weeks)
        ):
            reason = "hold"
        if reason is None:
            continue
        fee = side_costs(price, pos.quantity, costs, buy=False)
        out.append(
            LiveFill(
                at, SWING_LANE, pos.entry_day, symbol, Side.SELL, pos.quantity, price, fee, reason
            )
        )
    return out
