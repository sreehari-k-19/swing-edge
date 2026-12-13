"""Backtest validation: Monte Carlo reshuffle and Gate B pass criteria (spec: backtesting)."""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from swing_edge.domain.journal.stats import PerformanceStats

MC_RUNS = 1000  # spec: reshuffle trade order 1,000 times
MC_PERCENTILE = 0.95
RISK_PER_TRADE = 0.01  # equity paths risk 1% of current equity per trade (spec)

# Gate B pass criteria (spec: backtesting and validation)
MIN_EXPECTANCY_R = 0.3
MIN_PROFIT_FACTOR = 1.4
MIN_TRADES = 200
MAX_MC_DRAWDOWN = 0.20
MIN_PROFITABLE_REGIMES = 2
# Overfitting guard (AI plan): more than 20 variants tried raises the expectancy bar.
MAX_FREE_VARIANTS = 20
STRICT_EXPECTANCY_R = 0.4


def required_expectancy(variants_tried: int) -> float:
    return STRICT_EXPECTANCY_R if variants_tried > MAX_FREE_VARIANTS else MIN_EXPECTANCY_R


@dataclass(frozen=True, slots=True)
class MonteCarloResult:
    drawdown_p95: float  # 95th percentile of max drawdown across reshuffles
    losing_streak_p95: int  # 95th percentile of the longest losing streak


@dataclass(frozen=True, slots=True)
class GateCheck:
    name: str
    value: float
    required: str
    passed: bool


def monte_carlo(
    r_multiples: Sequence[float], runs: int = MC_RUNS, seed: int = 7
) -> MonteCarloResult:
    """Reshuffle trade order; compound at 1% risk per trade; report the 95th percentiles."""
    if not r_multiples:
        return MonteCarloResult(0.0, 0)
    rng = random.Random(seed)
    drawdowns, streaks = [], []
    trades = list(r_multiples)
    for _ in range(runs):
        rng.shuffle(trades)
        drawdowns.append(_path_drawdown(trades))
        streaks.append(_longest_losing_streak(trades))
    return MonteCarloResult(_percentile(drawdowns), int(_percentile(streaks)))


def gate_b(
    overall: PerformanceStats,
    by_regime: Mapping[str, PerformanceStats],
    mc: MonteCarloResult,
    variants_tried: int = 1,
) -> list[GateCheck]:
    """Each Gate B criterion with its value and pass/fail (paper-trading check comes later)."""
    profitable = sum(1 for s in by_regime.values() if s.trades and s.expectancy_r > 0)
    need = required_expectancy(variants_tried)
    return [
        GateCheck("expectancy_r", overall.expectancy_r, f"> {need}", overall.expectancy_r > need),
        GateCheck("profit_factor", overall.profit_factor, f"> {MIN_PROFIT_FACTOR}",
                  overall.profit_factor > MIN_PROFIT_FACTOR),
        GateCheck("trades", overall.trades, f"> {MIN_TRADES}", overall.trades > MIN_TRADES),
        GateCheck("mc_drawdown_p95", mc.drawdown_p95, f"< {MAX_MC_DRAWDOWN:.0%}",
                  mc.drawdown_p95 < MAX_MC_DRAWDOWN),
        GateCheck("profitable_regimes", profitable, f">= {MIN_PROFITABLE_REGIMES} of 3",
                  profitable >= MIN_PROFITABLE_REGIMES),
    ]  # fmt: skip


def _path_drawdown(trades: Sequence[float]) -> float:
    equity = peak = 1.0
    worst = 0.0
    for r in trades:
        equity *= 1 + RISK_PER_TRADE * r
        peak = max(peak, equity)
        worst = max(worst, (peak - equity) / peak)
    return worst


def _longest_losing_streak(trades: Sequence[float]) -> int:
    longest = current = 0
    for r in trades:
        current = current + 1 if r <= 0 else 0
        longest = max(longest, current)
    return longest


def _percentile(values: Sequence[float]) -> float:
    ordered = sorted(values)
    return float(ordered[min(len(ordered) - 1, int(MC_PERCENTILE * len(ordered)))])
