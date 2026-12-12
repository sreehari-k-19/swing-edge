from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from swing_edge.domain.market.indicators import add_indicators
from swing_edge.domain.market.models import Regime
from swing_edge.domain.signals.models import SetupType
from swing_edge.domain.signals.trend_pullback import (
    features_at,
    trend_pullback_days,
    trend_pullback_signals,
)

N = 30
T = N - 1  # trigger row
DAYS = [date(2024, 1, 1) + timedelta(days=i) for i in range(N)]


def frame() -> pd.DataFrame:
    """Hand-built indicator rows where the last row is a valid trigger."""
    close = np.full(N, 110.0)
    df = pd.DataFrame(
        {
            "open": close,
            "high": close + 1,
            "low": close - 1,
            "close": close,
            "volume": np.full(N, 1000.0),
            "sma_20": np.full(N, 105.0),
            "sma_50": np.full(N, 100.0),
            "sma_200": np.full(N, 90.0),
            "rsi_14": np.full(N, 60.0),
            "atr_14": np.full(N, 2.0),
            "vol_sma_20": np.full(N, 800.0),
            "ret_63": np.full(N, 0.12),
        },
        index=DAYS,
    )
    df.loc[DAYS[T - 2], ["low", "rsi_14"]] = [105.5, 44.0]  # touched SMA20 (within 1%)
    df.loc[DAYS[T - 1], ["high", "close"]] = [108.0, 107.0]
    df.loc[DAYS[T], "close"] = 109.0  # closes above prior high 108
    return df


def test_trigger_found_only_on_last_row() -> None:
    hits = trend_pullback_days(frame())
    assert hits.tolist() == [False] * T + [True]


@pytest.mark.parametrize(
    ("column", "row", "value"),
    [
        ("close", T, 107.5),  # not above prior high 108
        ("sma_50", T, 112.0),  # close below 50 DMA
        ("sma_200", T, 112.0),  # close below 200 DMA
        ("low", T - 2, 106.5),  # never came within 1% of SMA20 (106.05)
        ("rsi_14", T - 2, 38.0),  # pullback too deep: RSI under 40
        ("rsi_14", T - 2, 51.0),  # RSI never got down to 50
    ],
)
def test_each_condition_required(column: str, row: int, value: float) -> None:
    df = frame()
    df.loc[DAYS[row], column] = value
    assert not trend_pullback_days(df).iloc[T]


def test_touch_must_be_within_window() -> None:
    df = frame()
    df.loc[DAYS[T - 2], ["low", "rsi_14"]] = [109.0, 60.0]
    df.loc[DAYS[T - 7], ["low", "rsi_14"]] = [104.0, 44.0]  # too long ago
    assert not trend_pullback_days(df).iloc[T]


def test_no_look_ahead() -> None:
    df = frame()
    full = trend_pullback_days(df)
    cut = trend_pullback_days(df.iloc[: T - 3])
    assert full.iloc[: T - 3].tolist() == cut.tolist()


def test_features() -> None:
    f = features_at(frame(), T)
    assert f["dist_sma20"] == pytest.approx(109 / 105 - 1)
    assert f["rsi_low_pullback"] == 44.0
    assert f["volume_ratio"] == 1.25
    assert f["atr_pct"] == pytest.approx(2 / 109)
    assert f["pullback_depth"] == pytest.approx(105.5 / 111 - 1)


def test_signals_need_a_regime() -> None:
    df = frame()
    [signal] = trend_pullback_signals("ABC", df, {DAYS[T]: Regime.NEUTRAL})
    assert (signal.as_of, signal.setup, signal.regime) == (
        DAYS[T],
        SetupType.TREND_PULLBACK,
        Regime.NEUTRAL,
    )
    assert signal.close == 109.0
    assert signal.features["rsi_low_pullback"] == 44.0
    assert trend_pullback_signals("ABC", df, {DAYS[T]: None}) == []


def test_missing_columns() -> None:
    with pytest.raises(ValueError, match="sma_20"):
        trend_pullback_days(frame().drop(columns=["sma_20"]))


def test_runs_on_real_indicator_output() -> None:
    rng = np.random.default_rng(3)
    n = 400
    close = 100 * np.exp(np.cumsum(rng.normal(0.001, 0.015, n)))
    bars = pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": rng.integers(1000, 5000, n),
        },
        index=pd.date_range("2020-01-01", periods=n, freq="B"),
    )
    hits = trend_pullback_days(add_indicators(bars))
    assert hits.dtype == bool
    assert not hits.iloc[:200].any()  # no 200 DMA yet


def test_one_signal_per_pullback() -> None:
    df = frame()
    extra = df.iloc[[-1]].copy()
    extra.index = [DAYS[-1] + timedelta(days=1)]
    extra["close"] = 111.0  # also above the prior high (110) the next day
    df2 = pd.concat([df, extra])
    hits = trend_pullback_days(df2)
    assert hits.iloc[T] and not hits.iloc[T + 1]
