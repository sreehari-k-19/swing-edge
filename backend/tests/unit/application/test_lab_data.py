import numpy as np
import pandas as pd

from swing_edge.application.backtest.lab_data import lab_inputs_from
from tests.unit.application.backtest.test_lab_hook import DAYS, market


def test_volume_panels_exist_only_when_bars_have_high_low_volume() -> None:
    plain = lab_inputs_from(market())
    assert plain.adx is None and plain.obv_trend is None  # fixture bars have no high or low

    data = market()
    for frame in data.bars.values():
        frame["high"] = frame["close"] * 1.01
        frame["low"] = frame["close"] * 0.99
    full = lab_inputs_from(data)
    assert full.adx is not None and full.obv_trend is not None
    assert full.adx.shape == full.base.closes.shape == full.obv_trend.shape
    assert pd.notna(full.adx.iloc[-1]).all() and np.isfinite(full.obv_trend.iloc[-1]).all()
    assert len(DAYS) > 100  # enough history for both warm-ups
