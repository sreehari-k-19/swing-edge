"""Gate 3 setup: trend pullback (spec: strategy engine, Gate 3). Pure, vectorised.

Spec rule: price above 50 and 200 DMA, pulls back to the 20 DMA, RSI(14) 40 to 50,
closes back above the prior day's high. On trigger day T (adjusted prices):
1. close(T) > SMA50(T) and close(T) > SMA200(T)
2. some day in the PULLBACK_DAYS bars before T had low <= SMA20 x (1 + TOUCH_TOLERANCE)
3. the lowest RSI(14) over those bars is between 40 and 50
4. close(T) > high(T-1)
5. it did not already trigger in the PULLBACK_DAYS bars before T (one signal per pullback)
Every value uses data up to T's close only.

The ASSUMPTION choices below were confirmed by the user on 2026-12-12.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

import pandas as pd

from swing_edge.domain.market.models import Regime
from swing_edge.domain.signals.models import SetupType, Signal

# ASSUMPTION: "pulls back" = within the 5 bars before the trigger day.
PULLBACK_DAYS = 5
# ASSUMPTION: "to the 20 DMA" = low within 1% above the 20 DMA, or below it.
TOUCH_TOLERANCE = 0.01
# ASSUMPTION: RSI 40-50 is measured as the lowest RSI during the pullback window.
RSI_LOW, RSI_HIGH = 40.0, 50.0
HOLD_DAYS = (5, 10)  # spec: typical hold 5 to 10 days
DEPTH_LOOKBACK = 20  # bars used to find the high the pullback started from


@dataclass(frozen=True, slots=True)
class PullbackParams:
    """Tunable setup settings; defaults are the user-confirmed values above."""

    pullback_days: int = PULLBACK_DAYS
    touch_tolerance: float = TOUCH_TOLERANCE
    rsi_low: float = RSI_LOW
    rsi_high: float = RSI_HIGH


DEFAULT_PARAMS = PullbackParams()

REQUIRED = ("close", "high", "low", "volume", "sma_20", "sma_50", "sma_200", "rsi_14",
            "atr_14", "vol_sma_20", "ret_63")  # fmt: skip


def trend_pullback_days(ind: pd.DataFrame, params: PullbackParams = DEFAULT_PARAMS) -> pd.Series:
    """Boolean per bar: does the setup trigger at that close? `ind` from `add_indicators`."""
    missing = set(REQUIRED) - set(ind.columns)
    if missing:
        raise ValueError(f"missing indicator columns: {sorted(missing)}")
    trend = (ind["close"] > ind["sma_50"]) & (ind["close"] > ind["sma_200"])
    touched = ind["low"] <= ind["sma_20"] * (1 + params.touch_tolerance)
    window = params.pullback_days
    touched_recently = touched.shift(1).rolling(window, min_periods=window).max() == 1
    rsi_low = ind["rsi_14"].shift(1).rolling(window, min_periods=window).min()
    rsi_ok = rsi_low.between(params.rsi_low, params.rsi_high)
    trigger = ind["close"] > ind["high"].shift(1)
    raw = (trend & touched_recently & rsi_ok & trigger).fillna(False).astype(bool)
    # ASSUMPTION: one signal per pullback, so later triggers within the window are dropped.
    recent = raw.shift(1, fill_value=False).astype(int).rolling(window, min_periods=1).max()
    return raw & (recent == 0)


def features_at(ind: pd.DataFrame, pos: int) -> dict[str, float]:
    """Feature snapshot at row `pos`, logged with the signal (journal, scoring, ML later)."""
    row = ind.iloc[pos]
    window = ind.iloc[max(0, pos - PULLBACK_DAYS) : pos]
    recent_high = float(ind["high"].iloc[max(0, pos - DEPTH_LOOKBACK) : pos].max())
    close = float(row["close"])
    return {
        "dist_sma20": close / float(row["sma_20"]) - 1,
        "dist_sma50": close / float(row["sma_50"]) - 1,
        "dist_sma200": close / float(row["sma_200"]) - 1,
        "rsi_14": float(row["rsi_14"]),
        "rsi_low_pullback": float(window["rsi_14"].min()),
        "atr_pct": float(row["atr_14"]) / close,
        "volume_ratio": float(row["volume"]) / float(row["vol_sma_20"]),
        "ret_63": float(row["ret_63"]),
        # How far the pullback fell from the recent high (negative).
        "pullback_depth": float(window["low"].min()) / recent_high - 1,
    }


def trend_pullback_signals(
    symbol: str, ind: pd.DataFrame, regimes: Mapping[date, Regime | None]
) -> list[Signal]:
    """A `Signal` for every trigger day that has a known regime (score set later by Gate 5)."""
    signals = []
    triggered = trend_pullback_days(ind).to_numpy()
    for pos in triggered.nonzero()[0]:
        as_of = pd.Timestamp(ind.index[pos]).date()
        regime = regimes.get(as_of)
        if regime is None:
            continue
        signals.append(
            Signal(
                symbol=symbol,
                as_of=as_of,
                setup=SetupType.TREND_PULLBACK,
                regime=regime,
                close=float(ind["close"].iloc[pos]),
                features=features_at(ind, int(pos)),
            )
        )
    return signals
