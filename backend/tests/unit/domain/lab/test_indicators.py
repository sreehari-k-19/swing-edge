import numpy as np
import pandas as pd

from swing_edge.domain.lab.indicators import ADX_WINDOW, OBV_WINDOW, adx_panel, obv_trend_panel

N = 160


def bars(
    closes: np.ndarray, spread: float = 0.01
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    idx = pd.date_range("2026-01-01", periods=len(closes))
    c = pd.DataFrame({"A": closes}, index=idx)
    return c * (1 + spread), c * (1 - spread), c


def test_adx_is_high_in_a_trend_and_low_in_chop() -> None:
    up_h, up_l, up_c = bars(100 * 1.01 ** np.arange(N))
    chop = 100 + 2 * np.sin(np.arange(N))
    ch_h, ch_l, ch_c = bars(chop)
    trend = adx_panel(up_h, up_l, up_c)["A"].iloc[-1]
    flat = adx_panel(ch_h, ch_l, ch_c)["A"].iloc[-1]
    assert 0 <= flat < trend <= 100
    assert trend > 50 > flat


def test_adx_has_no_value_before_the_warm_up() -> None:
    h, low, c = bars(100 * 1.01 ** np.arange(N))
    adx = adx_panel(h, low, c)["A"]
    assert adx.iloc[: ADX_WINDOW - 1].isna().all()


def test_obv_trend_is_plus_one_when_every_day_rises_and_minus_one_when_every_day_falls() -> None:
    up = 100 * 1.01 ** np.arange(N)
    volume = pd.DataFrame({"A": 1000.0}, index=pd.date_range("2026-01-01", periods=N))
    _, _, c_up = bars(up)
    _, _, c_down = bars(up[::-1].copy())
    assert obv_trend_panel(c_up, volume)["A"].iloc[-1] == 1.0
    assert obv_trend_panel(c_down, volume)["A"].iloc[-1] == -1.0
    assert obv_trend_panel(c_up, volume)["A"].iloc[:OBV_WINDOW].isna().all()


def test_no_look_ahead_future_rows_do_not_change_today() -> None:
    rng = np.random.default_rng(1)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, N)))
    h, low, c = bars(closes)
    vol = pd.DataFrame({"A": rng.uniform(500, 1500, N)}, index=c.index)
    cut = 120
    full_adx, part_adx = adx_panel(h, low, c), adx_panel(h[:cut], low[:cut], c[:cut])
    full_obv, part_obv = obv_trend_panel(c, vol), obv_trend_panel(c[:cut], vol[:cut])
    assert np.allclose(full_adx[:cut].dropna(), part_adx.dropna())
    assert np.allclose(full_obv[:cut].dropna(), part_obv.dropna())
