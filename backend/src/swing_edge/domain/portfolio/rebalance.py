"""Monthly rebalance card for the v2 momentum portfolio (ADR 0005). Pure.

The card is made at a month-end close and filled at the next open. Selection and sizing are
the same functions the backtest uses, so paper/live and backtest cannot disagree.
"""

import itertools
from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pandas as pd

from swing_edge.domain.portfolio.momentum import MomentumParams, is_weak_market, select_portfolio
from swing_edge.domain.risk.costs import CostModel, side_costs
from swing_edge.domain.risk.money import floor_quantity

MARKET_OPEN = time(9, 15)  # NSE, IST
SATURDAY = 5


@dataclass(frozen=True, slots=True)
class CardLine:
    symbol: str
    quantity: int
    ref_price: Decimal  # last close; the fill happens at the next open


@dataclass(frozen=True, slots=True)
class RebalanceCard:
    as_of: date
    regime: str | None
    sells: tuple[CardLine, ...]
    buys: tuple[CardLine, ...]
    keeps: tuple[str, ...]
    notes: tuple[str, ...] = field(default=())

    def text(self) -> str:
        """Plain-text card for Telegram and the CLI."""
        lines = [f"Momentum rebalance card {self.as_of} (regime: {self.regime or 'unknown'})"]
        lines += [f"SELL {c.symbol} x{c.quantity} (ref {c.ref_price})" for c in self.sells]
        lines += [f"BUY  {c.symbol} x{c.quantity} (ref {c.ref_price})" for c in self.buys]
        lines.append(f"KEEP {', '.join(self.keeps) or '-'}")
        lines += list(self.notes)
        lines.append("Paper trading only. Orders fill at the next open.")
        return "\n".join(lines)


def buy_cost_rate(m: CostModel) -> Decimal:
    """Variable buy-side cost as a share of value (fixed fees are checked separately)."""
    return (
        m.stt_rate
        + m.stamp_duty_rate
        + m.slippage_rate
        + (m.exchange_rate + m.sebi_rate) * (1 + m.gst_rate)
    )


def buy_quantity(slot: Decimal, cash: Decimal, price: Decimal, costs: CostModel) -> int:
    """Shares for one equal-weight slot: never more than the cash on hand, costs included."""
    budget = min(slot, cash)
    if price <= 0 or budget <= 0:
        return 0
    qty = floor_quantity(budget / (price * (1 + buy_cost_rate(costs))))
    while qty > 0 and price * qty + side_costs(price, qty, costs, buy=True) > cash:
        qty -= 1
    return qty


def open_may_have_passed(card_day: date, now_ist: datetime) -> bool:
    """True once 9:15 on the first weekday after the card day is past (a caution flag only).

    Future exchange holidays are not known, so this can warn early; it changes no rule.
    """
    first = card_day + timedelta(days=1)
    while first.weekday() >= SATURDAY:
        first += timedelta(days=1)
    return (now_ist.date(), now_ist.time()) >= (first, MARKET_OPEN)


def is_month_end(day: date) -> bool:
    """True if the next weekday falls in another month (exchange holidays not known ahead)."""
    nxt = day + timedelta(days=1)
    while nxt.weekday() >= 5:  # noqa: PLR2004 - Sat/Sun
        nxt += timedelta(days=1)
    return nxt.month != day.month


def month_ends_due(trade_days: Iterable[date], *, after: date) -> list[date]:
    """Month-end card days later than `after`, oldest first (spec v2: rebalance at month-end).

    A past day counts when the data shows the next trading day in another month, so a missed
    run or a month ending on an exchange holiday is still found. The latest day counts when
    the calendar rule (`is_month_end`) says so.
    """
    days = sorted(d for d in trade_days if d > after)
    ends = [a for a, b in itertools.pairwise(days) if (a.year, a.month) != (b.year, b.month)]
    if days and is_month_end(days[-1]):
        ends.append(days[-1])
    return ends


def due_card_day(trade_days: Iterable[date], *, after: date) -> date | None:
    """The latest month-end card day later than `after`, or None."""
    ends = month_ends_due(trade_days, after=after)
    return ends[-1] if ends else None


def plan_rebalance(
    as_of: date,
    scores: pd.Series,
    *,
    universe: Set[str],
    holdings: Mapping[str, int],
    closes: Mapping[str, Decimal],
    cash: Decimal,
    params: MomentumParams,
    costs: CostModel,
    regime: str | None,
    restricted: Set[str] = frozenset(),
) -> RebalanceCard:
    """Targets by the backtest's rule; buy sizes from equity after the planned sells.

    `restricted` (NSE ASM/GSM surveillance that day) are never newly bought; holdings stay.
    """
    allow = not is_weak_market(regime)
    targets = select_portfolio(
        scores, universe, set(holdings), params, allow_new=allow, no_new=restricted
    )
    unrestricted = select_portfolio(scores, universe, set(holdings), params, allow_new=allow)
    skipped = sorted(s for s in unrestricted if s not in targets and s in restricted)
    sells = tuple(
        CardLine(s, q, closes.get(s, Decimal(0)))
        for s, q in sorted(holdings.items())
        if s not in targets
    )
    proceeds = sum(
        (
            c.ref_price * c.quantity - side_costs(c.ref_price, c.quantity, costs, buy=False)
            for c in sells
        ),
        Decimal(0),
    )
    equity = cash + sum((closes.get(s, Decimal(0)) * q for s, q in holdings.items()), Decimal(0))
    slot, free = equity / params.top_n, cash + proceeds
    buys: list[CardLine] = []
    notes: list[str] = []
    if is_weak_market(regime):
        notes.append("Weak market (Nifty < 200 DMA or VIX > 24): no new buys.")
    if skipped:
        notes.append(f"Skipped (NSE ASM/GSM surveillance): {', '.join(skipped)}")
    for s in [t for t in targets if t not in holdings]:
        price = closes.get(s)
        qty = buy_quantity(slot, free, price, costs) if price is not None else 0
        if price is None or qty < 1:
            notes.append(f"{s}: too little cash for one share")
            continue
        free -= price * qty + side_costs(price, qty, costs, buy=True)
        buys.append(CardLine(s, qty, price))
    keeps = tuple(sorted(s for s in holdings if s in targets))
    return RebalanceCard(as_of, regime, sells, tuple(buys), keeps, tuple(notes))
