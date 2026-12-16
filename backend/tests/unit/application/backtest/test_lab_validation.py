from dataclasses import replace

import pandas as pd
import pytest

from swing_edge.application.backtest.lab_data import lab_inputs_from
from swing_edge.application.backtest.lab_validation import (
    lab_checks,
    lab_walk_forward,
    spec_params,
    spec_variants,
)
from swing_edge.application.backtest.momentum import MomentumConfig
from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.lab.spec import (
    Block,
    GroupBy,
    StrategySpec,
    WeightedBlock,
    momentum_v2_spec,
)
from tests.unit.application.backtest.test_lab_hook import P, market

V2 = replace(momentum_v2_spec(), top_n=15, buffer_rank=20)


def test_variants_move_one_setting_and_stay_valid() -> None:
    spec = replace(
        momentum_v2_spec(),
        blocks=(WeightedBlock(Block.MOM_6_1, 1.0), WeightedBlock(Block.VOL_60, -0.5)),
    )  # top_n 20, buffer 30
    v = spec_variants(spec)
    assert v["base"] == spec
    assert v["top_n -20%"].top_n == 16 and "top_n +20%" not in v  # 24 is above 20: dropped
    assert (v["buffer -20%"].buffer_rank, v["buffer +20%"].buffer_rank) == (24, 36)
    assert v["weight vol_60 +20%"].blocks[1].weight == -0.6
    assert "weight mom_6_1 +20%" not in v  # 1.2 clamps to 1.0 = base
    assert v["weight mom_6_1 -20%"].blocks[0].weight == 0.8
    assert spec_params(v["top_n -20%"]).top_n == 16


def test_grouped_variants_name_the_group() -> None:
    one = (WeightedBlock(Block.MOM_6_1, 0.5),)
    grouped = StrategySpec(
        name="g",
        idea="",
        blocks=(),
        group_by=GroupBy.REGIME,
        group_weights=(("bullish", one), ("neutral", one), ("bearish", one)),
    )
    assert "neutral: weight mom_6_1 +20%" in spec_variants(grouped)


def test_v2_spec_alone_equals_v2_baseline() -> None:
    data = market()
    result = lab_walk_forward(
        data, lab_inputs_from(data), V2, MomentumConfig(params=P), variants={"base": V2}
    )
    assert [w.test_year for w in result.windows] == [2023]
    pd.testing.assert_series_equal(result.oos, result.v2_oos)
    assert result.windows[0].spec_return == result.windows[0].v2_return


def test_walk_forward_with_variants() -> None:
    data = market()
    calm = replace(
        V2, blocks=(WeightedBlock(Block.MOM_6_1, 1.0), WeightedBlock(Block.VOL_60, -0.5))
    )
    result = lab_walk_forward(data, lab_inputs_from(data), calm, MomentumConfig(params=P))
    assert result.windows[0].chosen in spec_variants(calm)
    assert set(result.variants_full) == set(spec_variants(calm))
    assert not result.oos.empty and len(result.oos) == len(result.v2_oos)


def test_gate_table_from_a_fixture_run() -> None:
    data = market()
    result = lab_walk_forward(
        data, lab_inputs_from(data), V2, MomentumConfig(params=P), variants={"base": V2}
    )
    nifty = pd.Series([1000 * 1.0002**i for i in range(len(data.days))], index=data.days)
    checks = lab_checks(result, nifty, n_trials=3)
    assert [c.name for c in checks][-3:] == [
        "beats_momentum_v2",
        "deflated_sharpe",
        "stable_at_20pct",
    ]
    by_name = {c.name: c for c in checks}
    assert not by_name["beats_momentum_v2"].passed  # v2 itself never beats v2
    assert 0.0 <= by_name["deflated_sharpe"].value <= 1.0


def test_target_variants_are_plus_and_minus_20_percent() -> None:
    v = spec_variants(replace(momentum_v2_spec(), target_pct=0.3))
    assert v["target -20%"].target_pct == pytest.approx(0.24)
    assert v["target +20%"].target_pct == pytest.approx(0.36)


def test_stop_variants() -> None:
    v = spec_variants(replace(momentum_v2_spec(), stop_pct=0.2))
    assert v["stop -20%"].stop_pct == pytest.approx(0.16)
    assert v["stop +20%"].stop_pct == pytest.approx(0.24)
    low = spec_variants(replace(momentum_v2_spec(), stop_pct=0.1))
    assert "stop -20%" not in low  # 0.08 clamps to 0.10 = base


def test_rebalance_days_variants_are_plus_and_minus_20_percent() -> None:
    v = spec_variants(replace(momentum_v2_spec(), rebalance_days=15))
    assert v["rebalance days -20%"].rebalance_days == 12
    assert v["rebalance days +20%"].rebalance_days == 18
    assert spec_variants(momentum_v2_spec()).keys().isdisjoint({"rebalance days -20%"})


def test_rebalance_days_must_be_in_range() -> None:
    with pytest.raises(InvalidModelError):
        replace(momentum_v2_spec(), rebalance_days=2)
    with pytest.raises(InvalidModelError):
        replace(momentum_v2_spec(), rebalance_days=60)
