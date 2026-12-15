"""Use case: risk numbers for the paper holdings (docs/phase-compare-and-steal.md, C3).

Read only and informational: it never changes a pick, size or stop.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from swing_edge.application.ports.repositories import (
    IndexRepository,
    PaperRepository,
    PriceRepository,
)
from swing_edge.application.use_cases.paper import adjusted_closes
from swing_edge.domain.risk.portfolio_risk import (
    CorrelatedPair,
    beta,
    correlation_pairs,
    cvar,
    value_at_risk,
    volatility,
)

LOOKBACK = timedelta(days=370)  # about one trading year of daily returns
CONFIDENCE = 0.95


@dataclass(frozen=True, slots=True)
class PortfolioRisk:
    as_of: date
    holdings: int
    beta: float | None  # against the benchmark index
    volatility: float | None  # annualised
    var_95: float | None  # one-day loss fraction
    cvar_95: float | None
    pairs: tuple[CorrelatedPair, ...]  # holdings that move almost together


def portfolio_risk(
    paper: PaperRepository,
    prices: PriceRepository,
    indices: IndexRepository,
    benchmark: str,
) -> PortfolioRisk | None:
    """Risk of the paper holdings at today's weights; None without holdings or prices."""
    held = {s: p.quantity for s, p in paper.positions().items() if p.quantity > 0}
    day = prices.latest_trade_date()
    if not held or day is None:
        return None
    closes = adjusted_closes(prices, set(held), day)
    if closes.empty:
        return None
    returns = closes.pct_change(fill_method=None).iloc[1:]
    weights = _weights(closes, held)
    book = (returns[list(weights.index)] * weights).sum(axis=1, min_count=1).dropna()
    bars = indices.get_bars(benchmark, day - LOOKBACK, day)
    market = pd.Series([b.close for b in bars], index=[b.trade_date for b in bars], dtype=float)
    return PortfolioRisk(
        as_of=day,
        holdings=len(weights),
        beta=beta(book, market.pct_change().dropna()),
        volatility=volatility(book),
        var_95=value_at_risk(book, CONFIDENCE),
        cvar_95=cvar(book, CONFIDENCE),
        pairs=tuple(correlation_pairs(returns[list(weights.index)])),
    )


def _weights(closes: pd.DataFrame, held: dict[str, int]) -> pd.Series:
    """Share of money in each holding at the last close (shares x price)."""
    last = closes.ffill().iloc[-1]
    value = pd.Series({s: float(last[s]) * q for s, q in held.items() if s in last.index})
    return value / value.sum()
