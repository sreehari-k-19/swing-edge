from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.lab_data import lab_inputs_from
from swing_edge.application.backtest.momentum import MomentumConfig, run_momentum
from swing_edge.domain.lab.score import composite_scores
from swing_edge.domain.lab.spec import Block, WeightedBlock, momentum_v2_spec
from swing_edge.domain.market.models import Regime
from swing_edge.domain.portfolio.momentum import MomentumParams

DAYS = [
    d for d in (date(2020, 1, 1) + timedelta(days=i) for i in range(4 * 365)) if d.weekday() < 5
]
P = MomentumParams(lookback=60, skip=10, top_n=15, buffer_rank=20)


def market() -> BacktestData:
    rng = np.random.default_rng(11)
    bars = {}
    for i in range(30):
        steps = rng.normal(rng.normal(0.0004, 0.0008), rng.uniform(0.008, 0.03), len(DAYS))
        close = 100 * np.exp(np.cumsum(steps))
        bars[f"S{i:02d}"] = pd.DataFrame(
            {"open": close * 1.001, "close": close, "volume": 1e5}, index=DAYS
        )
    regime = {d: (Regime.BEARISH if d.month == 3 else Regime.BULLISH) for d in DAYS}
    return BacktestData(
        days=DAYS,
        bars=bars,
        triggers={},
        universe={d: frozenset(bars) for d in DAYS},
        regime=regime,
    )


def test_v2_as_spec_equals_plain_v2() -> None:
    data = market()
    plain = run_momentum(data, MomentumConfig(params=P))
    spec = replace(momentum_v2_spec(), top_n=P.top_n, buffer_rank=P.buffer_rank)
    scores = composite_scores(spec, lab_inputs_from(data), P)
    as_spec = run_momentum(data, MomentumConfig(params=P, scores=scores))
    pd.testing.assert_series_equal(plain.equity, as_spec.equity)
    assert plain.costs_paid == as_spec.costs_paid and plain.exits == as_spec.exits
    assert len(plain.exits) > 10  # ranks really changed over time


def test_another_spec_changes_the_result() -> None:
    data = market()
    plain = run_momentum(data, MomentumConfig(params=P))
    calm = replace(
        momentum_v2_spec(),
        blocks=(WeightedBlock(Block.MOM_6_1, 1.0), WeightedBlock(Block.VOL_60, -1.0)),
        top_n=P.top_n,
        buffer_rank=P.buffer_rank,
    )
    scores = composite_scores(calm, lab_inputs_from(data), P)
    other = run_momentum(data, MomentumConfig(params=P, scores=scores))
    assert not other.equity.equals(plain.equity)


def test_adapter_builds_panels() -> None:
    inp = lab_inputs_from(market())
    assert inp.base.closes.shape == inp.base.opens.shape == inp.base.turnover.shape
    assert inp.base.regime[date(2020, 3, 2)] == "bearish"
    assert inp.news_mood is None and inp.base.vix.empty
