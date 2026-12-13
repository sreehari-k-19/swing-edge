from datetime import date, timedelta

import pandas as pd
import pytest

from swing_edge.domain.market.models import Regime
from swing_edge.domain.signals.breakout import BreakoutParams, breakout_days
from swing_edge.domain.signals.models import SetupType
from swing_edge.domain.signals.setups import HOLD_DAYS, detect, setup_allowed, setup_of
from swing_edge.domain.signals.trend_pullback import DEFAULT_PARAMS

N = 30
T = N - 1
DAYS = [date(2024, 1, 1) + timedelta(days=i) for i in range(N)]


def frame() -> pd.DataFrame:
    """Flat range 99-101 on volume 1000, then a breakout on the last bar."""
    df = pd.DataFrame(
        {
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 1000.0,
            "atr_14": 2.0,
        },
        index=DAYS,
    )
    df.loc[DAYS[T], ["open", "high", "low", "close", "volume"]] = [
        101.0,
        103.5,
        100.8,
        103.0,
        1600.0,
    ]
    return df


def test_breakout_on_last_bar_only() -> None:
    assert breakout_days(frame()).tolist() == [False] * T + [True]


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("close", 100.9),
        ("volume", 1500.0),
        ("low", 99.9),
    ],  # no new high / volume 1.5x not exceeded / range 3.6 > 3
)
def test_each_condition_required(column: str, value: float) -> None:
    df = frame()
    df.loc[DAYS[T], column] = value
    assert not breakout_days(df).iloc[T]


def test_cooldown_and_no_look_ahead() -> None:
    df = frame()
    extra = df.iloc[[-1]].copy()
    extra.index = [DAYS[-1] + timedelta(days=1)]
    extra[["high", "close", "volume"]] = [105.0, 104.8, 3000.0]
    df2 = pd.concat([df, extra])
    hits = breakout_days(df2)
    assert hits.iloc[T] and not hits.iloc[T + 1]
    assert breakout_days(df2.iloc[:T]).tolist() == hits.iloc[:T].tolist()


def test_params_and_missing_columns() -> None:
    assert not breakout_days(frame(), BreakoutParams(volume_mult=2.0)).iloc[T]
    with pytest.raises(ValueError, match="atr_14"):
        breakout_days(frame().drop(columns=["atr_14"]))


def test_registry() -> None:
    assert setup_of(BreakoutParams()) is SetupType.BREAKOUT
    assert setup_of(DEFAULT_PARAMS) is SetupType.TREND_PULLBACK
    assert HOLD_DAYS[SetupType.BREAKOUT] == (5, 15)
    assert detect(frame(), BreakoutParams()).iloc[T]
    assert setup_allowed(SetupType.BREAKOUT, Regime.BULLISH)
    assert not setup_allowed(SetupType.BREAKOUT, Regime.NEUTRAL)
    assert setup_allowed(SetupType.TREND_PULLBACK, Regime.NEUTRAL)
    assert not setup_allowed(SetupType.TREND_PULLBACK, Regime.BEARISH)
