"""Monthly rebalance card for the v2 momentum portfolio (ADR 0005). Pure.

The card is made at a month-end close and filled at the next open. Selection and sizing are
the same functions the backtest uses, so paper/live and backtest cannot disagree.
"""

from collections.abc import Mapping, Set
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

import pandas as pd

from swing_edge.domain.portfolio.momentum import MomentumParams, is_weak_market, select_portfolio
from swing_edge.domain.risk.costs import CostModel, side_costs
from swing_edge.domain.risk.money import floor_quantity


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


def is_month_end(day: date) -> bool:
    """True if the next weekday falls in another month (exchange holidays not known ahead)."""
    nxt = day + timedelta(days=1)
    while nxt.weekday() >= 5:  # noqa: PLR2004 - Sat/Sun
        nxt += timedelta(days=1)
    return nxt.month != day.month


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
