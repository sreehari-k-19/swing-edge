"""Setup registry: which detector, hold window and regimes belong to each setup. Pure."""

import pandas as pd

from swing_edge.domain.market.models import Regime
from swing_edge.domain.signals import breakout, rs_leader, trend_pullback
from swing_edge.domain.signals.breakout import BreakoutParams
from swing_edge.domain.signals.models import SetupType
from swing_edge.domain.signals.rs_leader import RSParams
from swing_edge.domain.signals.trend_pullback import PullbackParams

type SetupParams = PullbackParams | BreakoutParams | RSParams

HOLD_DAYS: dict[SetupType, tuple[int, int]] = {
    SetupType.TREND_PULLBACK: trend_pullback.HOLD_DAYS,
    SetupType.BREAKOUT: breakout.HOLD_DAYS,
    SetupType.RS_LEADER: rs_leader.HOLD_DAYS,
}


def setup_of(params: SetupParams) -> SetupType:
    if isinstance(params, BreakoutParams):
        return SetupType.BREAKOUT
    if isinstance(params, RSParams):
        return SetupType.RS_LEADER
    return SetupType.TREND_PULLBACK


def detect(ind: pd.DataFrame, params: PullbackParams | BreakoutParams) -> pd.Series:
    """Per-symbol trigger days (RS leader is cross-sectional: see `rs_leader_panel`)."""
    if isinstance(params, BreakoutParams):
        return breakout.breakout_days(ind, params)
    return trend_pullback.trend_pullback_days(ind, params)


def setup_allowed(setup: SetupType, regime: Regime) -> bool:
    """Gate 1 (spec): bullish allows all setups; neutral allows the pullback only."""
    if regime is Regime.BULLISH:
        return True
    return regime is Regime.NEUTRAL and setup is SetupType.TREND_PULLBACK
