"""Technical indicators on one stock's daily bars (spec: strategy, Gates 1-3). Pure pandas.

Every value on day T uses only bars up to and including T: no look-ahead.
RSI and ATR use Wilder smoothing (alpha = 1/n), the standard definition.
Feed split/bonus-adjusted prices.
"""

import pandas as pd

RSI_PERIOD = 14
ATR_PERIOD = 14
VOLUME_AVG_DAYS = 20
SMA_PERIODS = (10, 20, 50, 200)
# ASSUMPTION (confirmed by the user 2026-12-12): "recent swing low" = lowest low of 10 bars.
SWING_LOW_DAYS = 10
RETURN_3M_DAYS = 63  # about 3 months of trading days (relative strength)

OHLCV = ("open", "high", "low", "close", "volume")


def sma(values: pd.Series, period: int) -> pd.Series:
    """Simple moving average; NaN until `period` values exist."""
    return values.rolling(period, min_periods=period).mean()


def wilder(values: pd.Series, period: int) -> pd.Series:
    """Wilder's smoothing: seeded with a simple mean of the first `period` values."""
    out = pd.Series(float("nan"), index=values.index)
    valid = values.dropna()
    if len(valid) < period:
        return out
    start = valid.index[period - 1]
    seed = valid.iloc[:period].mean()
    smoothed = valid.loc[start:].copy()
    smoothed.iloc[0] = seed
    out.loc[start:] = smoothed.ewm(alpha=1 / period, adjust=False).mean()
    return out


def rsi(close: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    """Relative Strength Index (0-100)."""
    change = close.diff()
    gain = wilder(change.clip(lower=0), period)
    loss = wilder(-change.clip(upper=0), period)
    rs = gain / loss
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0).where(gain.notna())


def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = ATR_PERIOD) -> pd.Series:
    """Average True Range."""
    prev_close = close.shift(1)
    true_range = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1, skipna=False)
    if len(true_range):
        true_range.iloc[0] = high.iloc[0] - low.iloc[0]  # no previous close on day one
    return wilder(true_range, period)


def add_indicators(bars: pd.DataFrame) -> pd.DataFrame:
    """Copy of `bars` (columns `OHLCV`, sorted by date) with indicator columns added."""
    missing = set(OHLCV) - set(bars.columns)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")
    out = bars.copy()
    for period in SMA_PERIODS:
        out[f"sma_{period}"] = sma(out["close"], period)
    out["rsi_14"] = rsi(out["close"])
    out["atr_14"] = atr(out["high"], out["low"], out["close"])
    out["vol_sma_20"] = sma(out["volume"].astype(float), VOLUME_AVG_DAYS)
    out["swing_low_10"] = out["low"].rolling(SWING_LOW_DAYS, min_periods=SWING_LOW_DAYS).min()
    out["high_20"] = out["high"].rolling(20, min_periods=20).max()
    out["ret_63"] = out["close"].pct_change(RETURN_3M_DAYS, fill_method=None)
    return out
