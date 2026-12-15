"""ADX and OBV trend panels for the strategy lab (research only, ADR 0007). Pure.

Each value on day t uses data up to t's close only. Both are read-only features: a spec
using them must still pass the lab gate (walk-forward, +-20% stability) before any use.
"""

import numpy as np
import pandas as pd

ADX_WINDOW = 14  # Wilder's standard setting
OBV_WINDOW = 60  # about three months of trading days


def adx_panel(high: pd.DataFrame, low: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    """Wilder's ADX per symbol (0-100): trend strength, not direction. NaN during warm-up."""
    up = high.diff()
    down = -low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    prev = close.shift(1)
    true_range = np.maximum(high - low, np.maximum((high - prev).abs(), (low - prev).abs()))
    atr = _wilder(true_range)
    plus_di = 100 * _wilder(plus_dm) / atr
    minus_di = 100 * _wilder(minus_dm) / atr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
    out = _wilder(dx)
    first_valid = 2 * ADX_WINDOW - 1  # DM/TR need a day to start, DX another smoothing window
    out.iloc[: first_valid - 1] = np.nan
    return out


def _wilder(x: pd.DataFrame) -> pd.DataFrame:
    """Wilder smoothing (alpha = 1/window), only once a full window of data exists."""
    return x.ewm(alpha=1 / ADX_WINDOW, adjust=False, min_periods=ADX_WINDOW).mean()


def obv_trend_panel(close: pd.DataFrame, volume: pd.DataFrame) -> pd.DataFrame:
    """Net volume flow over 60 days as a share of the volume traded (-1 to +1).

    On-balance volume adds the day's volume on an up close and subtracts it on a down
    close. Dividing its 60-day change by the 60-day volume makes it comparable across stocks.
    """
    change = close.diff()
    sign = (change > 0).astype(float) - (change < 0).astype(float)  # +1 up, -1 down, 0 flat
    obv = (sign * volume).fillna(0.0).cumsum()
    traded = volume.rolling(OBV_WINDOW).sum()
    out = (obv - obv.shift(OBV_WINDOW)) / traded
    # The first close has no previous day, so a full window of signs needs one extra row.
    out.iloc[:OBV_WINDOW] = np.nan
    return out
