import numpy as np
import pandas as pd
import pandas_ta as ta
import pytest

from swing_edge.domain.market.indicators import add_indicators, atr, rsi, sma, wilder


def bars(n: int = 400, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.015, n)))
    open_ = close * (1 + rng.normal(0, 0.004, n))
    high = np.maximum(open_, close) * (1 + rng.uniform(0, 0.01, n))
    low = np.minimum(open_, close) * (1 - rng.uniform(0, 0.01, n))
    volume = rng.integers(10_000, 100_000, n)
    idx = pd.date_range("2020-01-01", periods=n, freq="B")
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx
    )


def test_sma_known_values() -> None:
    s = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    assert sma(s, 3).tolist()[2:] == [2.0, 3.0, 4.0]
    assert sma(s, 3).isna().sum() == 2


def test_wilder_seed_and_short_series() -> None:
    s = pd.Series([2.0, 4.0, 6.0, 8.0])
    out = wilder(s, 3)
    assert out.iloc[2] == 4.0  # seeded with the mean of the first 3
    assert out.iloc[3] == pytest.approx(4.0 + (8.0 - 4.0) / 3)
    assert wilder(pd.Series([1.0, 2.0]), 3).isna().all()


def test_rsi_extremes() -> None:
    up = pd.Series(np.arange(1.0, 31.0))
    down = pd.Series(np.arange(30.0, 0.0, -1.0))
    assert rsi(up).iloc[-1] == 100.0
    assert rsi(down).iloc[-1] == pytest.approx(0.0)
    assert rsi(up).iloc[:14].isna().all()


def test_atr_constant_range() -> None:
    n = 30
    close = pd.Series(np.full(n, 100.0))
    high, low = close + 2, close - 2
    assert atr(high, low, close).iloc[-1] == pytest.approx(4.0)


def test_matches_pandas_ta_after_warm_up() -> None:
    b = bars()
    ours = add_indicators(b)
    theirs_rsi = ta.rsi(b["close"], length=14)
    theirs_atr = ta.atr(b["high"], b["low"], b["close"], length=14)
    tail = slice(300, None)  # seeds differ; Wilder smoothing forgets the seed
    np.testing.assert_allclose(ours["rsi_14"].iloc[tail], theirs_rsi.iloc[tail], rtol=1e-6)
    np.testing.assert_allclose(ours["atr_14"].iloc[tail], theirs_atr.iloc[tail], rtol=1e-6)
    np.testing.assert_allclose(
        ours["sma_50"].dropna(), ta.sma(b["close"], length=50).dropna(), rtol=1e-12
    )


def test_no_look_ahead() -> None:
    b = bars()
    full = add_indicators(b)
    cut = add_indicators(b.iloc[:250])
    pd.testing.assert_frame_equal(full.iloc[:250], cut)


def test_columns_and_warm_up() -> None:
    out = add_indicators(bars(260))
    for col in (
        "sma_10",
        "sma_20",
        "sma_50",
        "sma_200",
        "rsi_14",
        "atr_14",
        "vol_sma_20",
        "swing_low_10",
        "high_20",
        "ret_63",
    ):
        assert col in out.columns
    assert out["sma_200"].iloc[:199].isna().all()
    assert out["sma_200"].iloc[199:].notna().all()
    assert out["swing_low_10"].iloc[-1] == out["low"].iloc[-10:].min()
    assert out["high_20"].iloc[-1] == out["high"].iloc[-20:].max()


def test_missing_columns() -> None:
    with pytest.raises(ValueError, match="volume"):
        add_indicators(bars(30).drop(columns=["volume"]))


def test_empty_frame() -> None:
    empty = bars(1).iloc[:0]
    assert add_indicators(empty).empty
