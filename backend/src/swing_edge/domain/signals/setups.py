"""Setup registry: which detector, hold window and regimes belong to each setup. Pure."""

import pandas as pd

from swing_edge.domain.market.models import Regime
from swing_edge.domain.signals import breakout, trend_pullback
from swing_edge.domain.signals.breakout import BreakoutParams
from swing_edge.domain.signals.models import SetupType
from swing_edge.domain.signals.trend_pullback import PullbackParams

type SetupParams = PullbackParams | BreakoutParams

HOLD_DAYS: dict[SetupType, tuple[int, int]] = {
    SetupType.TREND_PULLBACK: trend_pullback.HOLD_DAYS,
    SetupType.BREAKOUT: breakout.HOLD_DAYS,
}


def setup_of(params: SetupParams) -> SetupType:
    return SetupType.BREAKOUT if isinstance(params, BreakoutParams) else SetupType.TREND_PULLBACK


def detect(ind: pd.DataFrame, params: SetupParams) -> pd.Series:
    """Trigger days for the setup the params belong to."""
    if isinstance(params, BreakoutParams):
        return breakout.breakout_days(ind, params)
    return trend_pullback.trend_pullback_days(ind, params)


def setup_allowed(setup: SetupType, regime: Regime) -> bool:
    """Gate 1 (spec): bullish allows all setups; neutral allows the pullback only."""
    if regime is Regime.BULLISH:
        return True
    return regime is Regime.NEUTRAL and setup is SetupType.TREND_PULLBACK
