"""Market regime, Gate 1 (spec: strategy engine). Pure.

Checked in this order, so every day gets exactly one regime:
1. Bearish: Nifty below its 200 DMA, or India VIX above 24.
2. Bullish: Nifty above its 50 DMA, 50 DMA above 200 DMA, and VIX below 18.
3. Neutral: everything else (Nifty between the averages, or VIX 18 to 24).
Missing inputs give no regime (None): callers must treat that as "no new trades".
"""

import math

import pandas as pd

from swing_edge.domain.market.indicators import sma
from swing_edge.domain.market.models import Regime

BULL_MAX_VIX = 18.0  # spec: VIX under 18 for bullish
BEAR_MIN_VIX = 24.0  # spec: VIX above 24 is bearish
FAST_DMA = 50
SLOW_DMA = 200


def classify_regime(close: float, sma_50: float, sma_200: float, vix: float) -> Regime | None:
    """Regime for one day from Nifty close, its 50/200 DMAs and India VIX close."""
    if any(math.isnan(v) for v in (close, sma_50, sma_200, vix)):
        return None
    if close < sma_200 or vix > BEAR_MIN_VIX:
        return Regime.BEARISH
    if close > sma_50 > sma_200 and vix < BULL_MAX_VIX:
        return Regime.BULLISH
    return Regime.NEUTRAL


def regime_series(nifty_close: pd.Series, vix_close: pd.Series) -> pd.Series:
    """Regime per Nifty trading day (index = dates). Uses only data up to each day."""
    vix = vix_close.reindex(nifty_close.index)
    fast, slow = sma(nifty_close, FAST_DMA), sma(nifty_close, SLOW_DMA)
    values = [
        classify_regime(float(c), float(f), float(s), float(v))
        for c, f, s, v in zip(nifty_close, fast, slow, vix, strict=True)
    ]
    return pd.Series(values, index=nifty_close.index, dtype=object)
