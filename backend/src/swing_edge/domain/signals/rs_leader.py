"""Gate 3 setup: relative-strength leader (spec: strategy engine, Gate 3). Pure, cross-sectional.

Spec rule: top 10% by 3-month return vs Nifty, sector index above its 50 DMA, tight 5-day
range; typical hold 10 to 15 days. On day T, among that day's universe:
1. the stock's 63-day return is in the top TOP_PCT of the universe
2. and above Nifty's 63-day return
3. the range of the last RANGE_DAYS bars (max high - min low) <= RANGE_ATR_MULT x ATR(14)
4. it did not trigger in the COOLDOWN bars before T

The sector condition is NOT applied in v1: no point-in-time sector history exists, and the
only source (yfinance) lacks delisted stocks, so using it would bring survivorship bias back.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

import pandas as pd

from swing_edge.domain.signals.cooldown import cooldown_frame

TOP_PCT = 0.10  # spec: top 10%
RANGE_DAYS = 5  # spec: 5-day range
# ASSUMPTION: "tight" = the 5-day high-low range is at most 2.5x ATR(14).
RANGE_ATR_MULT = 2.5
# ASSUMPTION: one signal per stock per 10 bars (leaders stay leaders for weeks).
COOLDOWN = 10
HOLD_DAYS = (10, 15)  # spec: typical hold 10 to 15 days


@dataclass(frozen=True, slots=True)
class RSParams:
    top_pct: float = TOP_PCT
    range_days: int = RANGE_DAYS
    range_atr_mult: float = RANGE_ATR_MULT
    cooldown: int = COOLDOWN


DEFAULT_RS = RSParams()


def tight_range(ind: pd.DataFrame, params: RSParams = DEFAULT_RS) -> pd.Series:
    """Per bar: is the last `range_days` high-low range within `range_atr_mult` x ATR?"""
    n = params.range_days
    span = ind["high"].rolling(n, min_periods=n).max() - ind["low"].rolling(n, min_periods=n).min()
    return (span <= params.range_atr_mult * ind["atr_14"]).fillna(False).astype(bool)


def rs_leader_panel(
    returns: pd.DataFrame,
    tight: pd.DataFrame,
    universe: Mapping[date, frozenset[str]],
    nifty_ret: Mapping[date, float],
    params: RSParams = DEFAULT_RS,
) -> pd.DataFrame:
    """Boolean panel (dates x symbols) of RS-leader triggers.

    `returns` holds each stock's 63-day return, `tight` the `tight_range` flag; both are
    indexed by date with one column per symbol. Only that day's universe is ranked.
    """
    in_universe = pd.DataFrame(
        {s: [s in universe.get(d, frozenset()) for d in returns.index] for s in returns.columns},
        index=returns.index,
    )
    ranked = returns.where(in_universe).rank(axis=1, pct=True)
    nifty = pd.Series(nifty_ret).reindex(returns.index)
    leader = (ranked > 1 - params.top_pct) & returns.gt(nifty, axis=0)
    tight_ok = tight.reindex_like(returns).eq(True)  # missing = not tight
    raw = (leader & tight_ok).eq(True)
    return cooldown_frame(raw, params.cooldown)
