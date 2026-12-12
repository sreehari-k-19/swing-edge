"""Portfolio statistics and the v2 Gate B (ADR 0005). Pure."""

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

import pandas as pd

from swing_edge.domain.journal.stats import max_drawdown

TRADING_DAYS = 252
MIN_POINTS = 2  # a return needs two values
MC_RUNS = 1000
# v2 Gate B (ADR 0005)
MIN_EXCESS_CAGR = 0.03
MIN_SHARPE = 0.8
# User decision 2026-12-12 (ADR 0005): the drawdown check is relative. The absolute 30% was
# stricter than holding the index itself (Nifty 200 scores ~40% on the same test).
MIN_PROFITABLE_YEAR_SHARE = 6 / 9


@dataclass(frozen=True, slots=True)
class PortfolioStats:
    cagr: float
    volatility: float
    sharpe: float  # annualised, risk-free rate 0 (conservative for comparison)
    max_drawdown: float
    profitable_years: int
    years: int


@dataclass(frozen=True, slots=True)
class GateCheck:
    name: str
    value: float
    required: str
    passed: bool


def portfolio_stats(equity: pd.Series) -> PortfolioStats:
    """From a daily equity curve (date index)."""
    if len(equity) < MIN_POINTS:
        return PortfolioStats(0.0, 0.0, 0.0, 0.0, 0, 0)
    daily = equity.pct_change().dropna()
    days = (pd.Timestamp(equity.index[-1]) - pd.Timestamp(equity.index[0])).days
    years = max(days / 365.25, 1e-9)
    cagr = float((equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1)
    vol = float(daily.std() * math.sqrt(TRADING_DAYS))
    sharpe = float(daily.mean() / daily.std() * math.sqrt(TRADING_DAYS)) if daily.std() > 0 else 0.0
    yearly = yearly_returns(equity)
    return PortfolioStats(
        cagr, vol, sharpe, max_drawdown(equity), sum(r > 0 for r in yearly.values()), len(yearly)
    )


def yearly_returns(equity: pd.Series) -> dict[int, float]:
    out: dict[int, float] = {}
    by_year = equity.groupby([pd.Timestamp(d).year for d in equity.index])
    prev: float | None = None
    for year, series in by_year:
        start = prev if prev is not None else float(series.iloc[0])
        out[int(year)] = float(series.iloc[-1]) / start - 1  # type: ignore[call-overload]
        prev = float(series.iloc[-1])
    return out


def monthly_returns(equity: pd.Series) -> list[float]:
    keys = [f"{pd.Timestamp(d).year:04d}-{pd.Timestamp(d).month:02d}" for d in equity.index]
    months = equity.groupby(keys).last()
    return [float(r) for r in months.pct_change().dropna()]


def mc_drawdown(monthly: Sequence[float], runs: int = MC_RUNS, seed: int = 7) -> float:
    """95th percentile max drawdown over reshuffled monthly returns."""
    if not monthly:
        return 0.0
    rng = random.Random(seed)
    values, results = list(monthly), []
    for _ in range(runs):
        rng.shuffle(values)
        equity = peak = 1.0
        worst = 0.0
        for r in values:
            equity *= 1 + r
            peak = max(peak, equity)
            worst = max(worst, (peak - equity) / peak)
        results.append(worst)
    results.sort()
    return results[min(len(results) - 1, int(0.95 * len(results)))]


def gate_b_v2(
    strategy: PortfolioStats, benchmark: PortfolioStats, mc_dd: float, bench_mc_dd: float
) -> list[GateCheck]:
    share = strategy.profitable_years / strategy.years if strategy.years else 0.0
    excess = strategy.cagr - benchmark.cagr
    return [
        GateCheck("excess_cagr", excess, f"> {MIN_EXCESS_CAGR:.0%}", excess > MIN_EXCESS_CAGR),
        GateCheck("sharpe", strategy.sharpe,
                  f"> {MIN_SHARPE} and > benchmark {benchmark.sharpe:.2f}",
                  strategy.sharpe > MIN_SHARPE and strategy.sharpe > benchmark.sharpe),
        GateCheck("mc_drawdown_p95", mc_dd, f"< benchmark {bench_mc_dd:.1%}", mc_dd < bench_mc_dd),
        GateCheck("profitable_years", share, ">= 6 of 9", share >= MIN_PROFITABLE_YEAR_SHARE),
    ]  # fmt: skip
