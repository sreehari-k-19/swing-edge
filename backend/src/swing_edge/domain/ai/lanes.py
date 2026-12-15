"""One comparable row per paper lane (v2, AI picks, AI plan): same maths for all."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import pandas as pd

from swing_edge.domain.journal.stats import max_drawdown

# Under about 3 months a paper result is noise (docs/phase-compare-and-steal.md, C1).
MIN_DAYS_FOR_VERDICT = 90


@dataclass(frozen=True, slots=True)
class LaneSummary:
    name: str
    has_data: bool
    total: float | None  # equity curve (start = 1) end value minus 1
    benchmark_total: float | None
    max_drawdown: float | None  # positive fraction
    trades: int
    win_rate: float | None
    days: int  # calendar days from first to last point
    too_early: bool


def summarize_lane(
    name: str,
    equity: pd.Series,
    benchmark: pd.Series,
    trade_returns: Sequence[float],
) -> LaneSummary:
    """Summarise one lane. `equity` and `benchmark` are curves starting at 1, dated index."""
    if equity.empty:
        return LaneSummary(name, False, None, None, None, 0, None, 0, True)
    days = (equity.index[-1] - equity.index[0]).days
    wins = sum(r > 0 for r in trade_returns)
    return LaneSummary(
        name=name,
        has_data=True,
        total=float(equity.iloc[-1] / equity.iloc[0] - 1),
        benchmark_total=_total(benchmark),
        max_drawdown=max_drawdown(equity),
        trades=len(trade_returns),
        win_rate=wins / len(trade_returns) if trade_returns else None,
        days=days,
        too_early=days < MIN_DAYS_FOR_VERDICT,
    )


def curve_with_start(first_day: date, equity: pd.Series) -> pd.Series:
    """Put the starting 1.0 on `first_day` in front of a curve that only has period ends.

    The pick scorecard indexes equity by each period's exit day, so its first point is
    already after one period; without the start the first period would not count.
    """
    if equity.empty:
        return equity
    start = pd.Series([1.0], index=[first_day])
    return pd.Series(pd.concat([start, equity]), dtype=float)


def _total(curve: pd.Series) -> float | None:
    return float(curve.iloc[-1] / curve.iloc[0] - 1) if not curve.empty else None
