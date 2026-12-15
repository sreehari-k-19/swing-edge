"""Portfolio risk numbers: beta, VaR, CVaR, volatility, correlation. Pure, info only.

Shown next to the picks; they never change a signal, size or stop
(docs/phase-compare-and-steal.md, C3).
"""

import math
from dataclasses import dataclass

import pandas as pd

TRADING_DAYS = 252
MIN_RETURNS = 20  # fewer daily returns than this and a tail number is noise
HIGH_CORRELATION = 0.8  # pairs above this move almost together


@dataclass(frozen=True, slots=True)
class CorrelatedPair:
    first: str
    second: str
    correlation: float


def beta(asset: pd.Series, market: pd.Series) -> float | None:
    """Slope of the asset's daily returns on the market's; None if too short or market flat."""
    both = pd.concat([asset, market], axis=1).dropna()
    if len(both) < 2:  # noqa: PLR2004 - a slope needs two points
        return None
    variance = float(both.iloc[:, 1].var())
    if variance == 0.0 or math.isnan(variance):
        return None
    return float(both.iloc[:, 0].cov(both.iloc[:, 1]) / variance)


def value_at_risk(returns: pd.Series, confidence: float = 0.95) -> float | None:
    """Historical daily VaR as a positive loss fraction (0.03 = lose 3% on a bad day)."""
    clean = returns.dropna()
    if len(clean) < MIN_RETURNS:
        return None
    return float(-clean.quantile(1 - confidence))


def cvar(returns: pd.Series, confidence: float = 0.95) -> float | None:
    """Mean loss on the days at or beyond the VaR cut-off, as a positive fraction."""
    clean = returns.dropna()
    if len(clean) < MIN_RETURNS:
        return None
    cutoff = clean.quantile(1 - confidence)
    return float(-clean[clean <= cutoff].mean())


def volatility(returns: pd.Series) -> float | None:
    """Annualised standard deviation of daily returns."""
    clean = returns.dropna()
    if len(clean) < 2:  # noqa: PLR2004
        return None
    return float(clean.std() * math.sqrt(TRADING_DAYS))


def correlation_pairs(
    returns: pd.DataFrame, threshold: float = HIGH_CORRELATION
) -> list[CorrelatedPair]:
    """Pairs of columns whose daily returns correlate above `threshold`, strongest first."""
    matrix = returns.corr().to_numpy()
    names = [str(c) for c in returns.columns]
    pairs = [
        CorrelatedPair(names[i], names[j], float(matrix[i, j]))
        for i in range(len(names))
        for j in range(i + 1, len(names))
        if float(matrix[i, j]) >= threshold
    ]
    return sorted(pairs, key=lambda p: -p.correlation)
