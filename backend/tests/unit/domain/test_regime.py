import math

import numpy as np
import pandas as pd
import pytest

from swing_edge.domain.market.models import Regime
from swing_edge.domain.market.regime import classify_regime, regime_series

NAN = math.nan
B, N, X = Regime.BULLISH, Regime.NEUTRAL, Regime.BEARISH


@pytest.mark.parametrize(
    ("close", "s50", "s200", "vix", "expected"),
    [
        (110, 105, 100, 15, B),  # trend up, calm
        (110, 105, 100, 18, N),  # VIX 18 is not "under 18"
        (110, 105, 100, 24, N),  # VIX 24 is still neutral
        (110, 105, 100, 24.01, X),  # VIX above 24
        (102, 105, 100, 15, N),  # between the averages
        (99, 105, 100, 12, X),  # below 200 DMA
        (110, 98, 100, 12, N),  # above both, but 50 DMA below 200 DMA
        (NAN, 105, 100, 15, None),
        (110, 105, NAN, 15, None),  # 200 DMA not ready
        (110, 105, 100, NAN, None),  # VIX missing
    ],
)
def test_classify(
    close: float, s50: float, s200: float, vix: float, expected: Regime | None
) -> None:
    assert classify_regime(close, s50, s200, vix) is expected


def series(n: int = 260, drift: float = 0.002) -> pd.Series:
    idx = pd.date_range("2020-01-01", periods=n, freq="B").date
    return pd.Series(100 * np.exp(np.arange(n) * drift), index=idx)


def test_series_warm_up_and_uptrend() -> None:
    nifty = series()
    vix = pd.Series(14.0, index=nifty.index)
    out = regime_series(nifty, vix)
    assert out.iloc[:199].isna().all()
    assert (out.iloc[199:] == B).all()


def test_series_missing_vix_day_gives_none() -> None:
    nifty = series()
    vix = pd.Series(14.0, index=nifty.index).drop(nifty.index[-1])
    out = regime_series(nifty, vix)
    assert out.iloc[-1] is None
    assert out.iloc[-2] is B


def test_series_crash_turns_bearish() -> None:
    nifty = series()
    nifty.iloc[-5:] = nifty.iloc[-6] * 0.5  # crash below the 200 DMA
    out = regime_series(nifty, pd.Series(30.0, index=nifty.index))
    assert out.iloc[-1] is X
