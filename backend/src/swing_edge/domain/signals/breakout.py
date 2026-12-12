"""Gate 3 setup: breakout (spec: strategy engine, Gate 3). Pure, vectorised.

Spec rule: close at a 20-day high, volume above 1.5x the 20-day average, range under
1.5x ATR; typical hold 5 to 15 days. On trigger day T (adjusted prices):
1. close(T) > highest high of the LOOKBACK bars before T
2. volume(T) > VOLUME_MULT x average volume of the LOOKBACK bars before T
3. high(T) - low(T) < RANGE_ATR_MULT x ATR(14) of the day before
4. it did not already trigger in the COOLDOWN bars before T (one signal per breakout)
Every value uses data up to T's close only.
"""

from dataclasses import dataclass

import pandas as pd

# ASSUMPTION: "close at a 20-day high" = close above the highest high of the prior 20 bars.
LOOKBACK = 20
VOLUME_MULT = 1.5  # spec
RANGE_ATR_MULT = 1.5  # spec
# ASSUMPTION: baselines (volume average, ATR) use the bars before T, not T itself.
# ASSUMPTION: one signal per breakout: no repeat within 5 bars.
COOLDOWN = 5
HOLD_DAYS = (5, 15)  # spec: typical hold 5 to 15 days

REQUIRED = ("close", "high", "low", "volume", "atr_14")


@dataclass(frozen=True, slots=True)
class BreakoutParams:
    lookback: int = LOOKBACK
    volume_mult: float = VOLUME_MULT
    range_atr_mult: float = RANGE_ATR_MULT
    cooldown: int = COOLDOWN


DEFAULT_BREAKOUT = BreakoutParams()


def breakout_days(ind: pd.DataFrame, params: BreakoutParams = DEFAULT_BREAKOUT) -> pd.Series:
    """Boolean per bar: does the breakout trigger at that close? `ind` from `add_indicators`."""
    missing = set(REQUIRED) - set(ind.columns)
    if missing:
        raise ValueError(f"missing indicator columns: {sorted(missing)}")
    n = params.lookback
    prior_high = ind["high"].shift(1).rolling(n, min_periods=n).max()
    prior_volume = ind["volume"].shift(1).rolling(n, min_periods=n).mean()
    new_high = ind["close"] > prior_high
    volume_ok = ind["volume"] > params.volume_mult * prior_volume
    range_ok = (ind["high"] - ind["low"]) < params.range_atr_mult * ind["atr_14"].shift(1)
    raw = (new_high & volume_ok & range_ok).fillna(False).astype(bool)
    recent = (
        raw.shift(1, fill_value=False).astype(int).rolling(params.cooldown, min_periods=1).max()
    )
    return raw & (recent == 0)
