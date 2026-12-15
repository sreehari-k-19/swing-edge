"""Total-return series, Sharpe above a risk-free rate, and results without some years. Pure."""

import math
from collections.abc import Set

import pandas as pd

from swing_edge.domain.portfolio.stats import MIN_POINTS, TRADING_DAYS


def total_return_index(closes: pd.Series, div_yield_pct: pd.Series) -> pd.Series:
    """Price index plus its yearly dividend yield, spread evenly over trading days.

    A close estimate of the official total-return index, built from NSE's own daily files.
    """
    daily = closes.pct_change().fillna(0.0)
    extra = div_yield_pct.reindex(closes.index).ffill().fillna(0.0) / 100 / TRADING_DAYS
    extra.iloc[0] = 0.0
    return (1 + daily + extra).cumprod()


def excess_sharpe(equity: pd.Series, risk_free: float) -> float:
    """Annualised Sharpe of daily returns above `risk_free` (yearly)."""
    if len(equity) < MIN_POINTS:
        return 0.0
    daily = equity.pct_change().dropna() - ((1 + risk_free) ** (1 / TRADING_DAYS) - 1)
    spread = daily.std()
    return float(daily.mean() / spread * math.sqrt(TRADING_DAYS)) if spread > 0 else 0.0


def without_years(equity: pd.Series, years: Set[int]) -> pd.Series:
    """The curve with those calendar years' daily returns removed and the rest chained.

    Dates stay, so yearly return figures are per year that is left.
    """
    daily = equity.pct_change().fillna(0.0)
    keep = [pd.Timestamp(d).year not in years for d in equity.index]
    return (1 + daily[keep]).cumprod() * float(equity.iloc[0])


def yearly_rate(equity: pd.Series) -> float:
    """Yearly return counting trading days, so removed years do not stretch the span."""
    if len(equity) < MIN_POINTS:
        return 0.0
    years = (len(equity) - 1) / TRADING_DAYS
    return float((equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1)
