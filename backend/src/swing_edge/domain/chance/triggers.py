"""v3 entry triggers (ADR 0011, docs/phase-v3-chance-swing.md). Pure, vectorised.

A stock may trigger only while it is a momentum leader (top K by v2's 6-1 score). Every
value on day T uses bars up to T's close only; baselines use the bars before T.
"""

from dataclasses import dataclass

import pandas as pd

from swing_edge.core.errors import InvalidModelError

LEADER_TOP_K = 40  # plan v3: only the momentum top 40
MAX_TOP_K = 100
BREAKOUT_LOOKBACK = 20  # plan v3: new 20-day high
BREAKOUT_VOLUME_MULT = 1.5  # plan v3: volume above 1.5x its 20-day average
PULLBACK_MA_DAYS = 20  # plan v3: pullback to the 20-day average
PULLBACK_BAND = 0.02  # low within 2% above the average counts as "at the average"
# Search bounds for the lab (ADR 0011): wide enough to test ±20%, narrow enough to stay sane.
LOOKBACK_RANGE = (5, 120)
VOLUME_MULT_RANGE = (1.0, 5.0)
MA_DAYS_RANGE = (5, 100)
BAND_RANGE = (0.0, 0.1)

REQUIRED = ("high", "low", "close", "volume")


@dataclass(frozen=True, slots=True)
class BreakoutVolume:
    """Close above the highest high of the prior `lookback` bars, on heavy volume."""

    lookback: int = BREAKOUT_LOOKBACK
    volume_mult: float = BREAKOUT_VOLUME_MULT

    def __post_init__(self) -> None:
        if not LOOKBACK_RANGE[0] <= self.lookback <= LOOKBACK_RANGE[1]:
            raise InvalidModelError(f"breakout lookback {self.lookback} outside 5-120")
        if not VOLUME_MULT_RANGE[0] <= self.volume_mult <= VOLUME_MULT_RANGE[1]:
            raise InvalidModelError(f"volume_mult {self.volume_mult} outside 1-5")


@dataclass(frozen=True, slots=True)
class PullbackTurn:
    """Yesterday's low touched the moving average; today closes above yesterday's high."""

    ma_days: int = PULLBACK_MA_DAYS
    band: float = PULLBACK_BAND

    def __post_init__(self) -> None:
        if not MA_DAYS_RANGE[0] <= self.ma_days <= MA_DAYS_RANGE[1]:
            raise InvalidModelError(f"pullback ma_days {self.ma_days} outside 5-100")
        if not BAND_RANGE[0] <= self.band <= BAND_RANGE[1]:
            raise InvalidModelError(f"pullback band {self.band} outside 0-0.1")


def leader_mask(scores: pd.DataFrame, top_k: int = LEADER_TOP_K) -> pd.DataFrame:
    """True where a symbol ranks in the top `top_k` scores that day (NaN never counts)."""
    if not 1 <= top_k <= MAX_TOP_K:
        raise InvalidModelError(f"top_k {top_k} outside 1-{MAX_TOP_K}")
    ranks = scores.rank(axis=1, ascending=False, method="first")
    return (ranks <= top_k).fillna(False).astype(bool)


def _check(bars: pd.DataFrame) -> None:
    missing = set(REQUIRED) - set(bars.columns)
    if missing:
        raise InvalidModelError(f"missing bar columns: {sorted(missing)}")


def breakout_volume_days(bars: pd.DataFrame, rule: BreakoutVolume) -> pd.Series:
    """Boolean per bar: breakout on volume at that close (adjusted daily bars)."""
    _check(bars)
    n = rule.lookback
    prior_high = bars["high"].shift(1).rolling(n, min_periods=n).max()
    prior_volume = bars["volume"].shift(1).rolling(n, min_periods=n).mean()
    hit = (bars["close"] > prior_high) & (bars["volume"] > rule.volume_mult * prior_volume)
    return hit.fillna(False).astype(bool)


def pullback_turn_days(bars: pd.DataFrame, rule: PullbackTurn) -> pd.Series:
    """Boolean per bar: a dip to the moving average turned up at that close."""
    _check(bars)
    n = rule.ma_days
    avg = bars["close"].rolling(n, min_periods=n).mean()
    touched = bars["low"].shift(1) <= avg.shift(1) * (1 + rule.band)
    turned = (bars["close"] > bars["high"].shift(1)) & (bars["close"] > avg)
    return (touched & turned).fillna(False).astype(bool)
