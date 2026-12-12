"""Performance statistics in R and rupees (spec: success targets, backtest pass criteria)."""

from collections.abc import Sequence
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True, slots=True)
class PerformanceStats:
    trades: int
    win_rate: float
    avg_win_r: float
    avg_loss_r: float
    expectancy_r: float  # mean R per trade, after costs
    profit_factor: float  # gross wins / gross losses (inf if no losses)
    max_drawdown: float  # largest peak-to-trough fall of the equity curve, as a fraction


def r_stats(r_multiples: Sequence[float], equity: pd.Series | None = None) -> PerformanceStats:
    """Stats from per-trade R multiples (net of costs) and an optional equity curve."""
    rs = [float(r) for r in r_multiples]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    gross_loss = -sum(losses)
    return PerformanceStats(
        trades=len(rs),
        win_rate=len(wins) / len(rs) if rs else 0.0,
        avg_win_r=sum(wins) / len(wins) if wins else 0.0,
        avg_loss_r=sum(losses) / len(losses) if losses else 0.0,
        expectancy_r=sum(rs) / len(rs) if rs else 0.0,
        profit_factor=sum(wins) / gross_loss if gross_loss > 0 else float("inf"),
        max_drawdown=max_drawdown(equity) if equity is not None else 0.0,
    )


def max_drawdown(equity: pd.Series) -> float:
    """Largest fall from a running peak, as a positive fraction (0.15 = 15%)."""
    if equity.empty:
        return 0.0
    peak = equity.cummax()
    return float(((peak - equity) / peak).max())
