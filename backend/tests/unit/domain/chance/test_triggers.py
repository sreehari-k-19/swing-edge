"""v3 triggers (ADR 0011): leaders, breakout on volume, pullback turn. No look-ahead."""

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.chance.triggers import (
    BreakoutVolume,
    PullbackTurn,
    breakout_volume_days,
    leader_mask,
    pullback_turn_days,
)


def _bars(close: list[float], volume: list[float] | None = None) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=len(close), freq="B")
    c = pd.Series(close, index=idx)
    return pd.DataFrame(
        {
            "open": c,
            "high": c * 1.01,
            "low": c * 0.99,
            "close": c,
            "volume": volume if volume is not None else [1000.0] * len(close),
        }
    )


def test_leader_mask_top_k_per_day() -> None:
    scores = pd.DataFrame({"A": [0.5, 0.1], "B": [0.3, 0.4], "C": [np.nan, 0.2]})
    mask = leader_mask(scores, top_k=2)
    assert mask.iloc[0].to_dict() == {"A": True, "B": True, "C": False}
    assert mask.iloc[1].to_dict() == {"A": False, "B": True, "C": True}


def test_leader_mask_rejects_bad_k() -> None:
    with pytest.raises(InvalidModelError):
        leader_mask(pd.DataFrame({"A": [1.0]}), top_k=0)


def test_breakout_needs_new_high_and_volume() -> None:
    close = [100.0] * 25 + [105.0]
    quiet = _bars(close)
    loud = _bars(close, [1000.0] * 25 + [2000.0])
    rule = BreakoutVolume(lookback=20, volume_mult=1.5)
    assert not breakout_volume_days(quiet, rule).iloc[-1]
    assert breakout_volume_days(loud, rule).iloc[-1]


def test_pullback_turn_fires_after_dip_to_average() -> None:
    up = [100.0 + 0.5 * i for i in range(30)]
    close = [*up, 110.0, 115.0]  # dip to the 20-day average, then a turn up
    rule = PullbackTurn(ma_days=20, band=0.02)
    days = pullback_turn_days(_bars(close), rule)
    assert days.iloc[-1]
    assert not days.iloc[-2]


@pytest.mark.parametrize(
    ("rule", "kwargs"),
    [
        (BreakoutVolume, {"lookback": 2}),
        (BreakoutVolume, {"volume_mult": 0.5}),
        (PullbackTurn, {"ma_days": 3}),
        (PullbackTurn, {"band": 0.2}),
    ],
)
def test_params_outside_bounds_raise(rule: type, kwargs: dict[str, float]) -> None:
    with pytest.raises(InvalidModelError):
        rule(**kwargs)


@settings(max_examples=40, deadline=None)
@given(
    st.lists(st.floats(50, 200), min_size=60, max_size=90),
    st.lists(st.floats(50, 200), min_size=1, max_size=20),
)
def test_no_look_ahead(close: list[float], future: list[float]) -> None:
    """Signals up to T do not change when later bars are added."""
    vol = [1000.0 + 37 * (i % 7) for i in range(len(close) + len(future))]
    past, full = _bars(close, vol[: len(close)]), _bars(close + future, vol)
    for fn, rule in (
        (breakout_volume_days, BreakoutVolume()),
        (pullback_turn_days, PullbackTurn()),
    ):
        a = fn(past, rule)  # type: ignore[operator]
        b = fn(full, rule).iloc[: len(close)]  # type: ignore[operator]
        pd.testing.assert_series_equal(a, b)
