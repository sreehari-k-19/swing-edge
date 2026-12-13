from dataclasses import replace

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.lab.spec import (
    MAX_BLOCKS,
    MAX_BUFFER_RANK,
    MIN_TOP_N,
    Block,
    Filter,
    GroupBy,
    SizeMode,
    StrategySpec,
    WeightedBlock,
    groups_of,
    momentum_v2_spec,
    spec_from_dict,
    spec_hash,
    spec_to_dict,
)

W = WeightedBlock


def low_vol_momentum() -> StrategySpec:
    return StrategySpec(
        name="Calm momentum",
        idea="momentum, but avoid very volatile stocks",
        blocks=(W(Block.MOM_6_1, 1.0), W(Block.VOL_60, -0.5)),
        filters=(Filter.ABOVE_DMA200,),
    )


def test_defaults_and_v2_spec() -> None:
    v2 = momentum_v2_spec()
    assert v2.blocks == (W(Block.MOM_6_1, 1.0),)
    assert (v2.top_n, v2.buffer_rank, v2.group_by) == (20, 30, GroupBy.NONE)


@pytest.mark.parametrize(
    "change",
    [
        {"blocks": ()},
        {"blocks": tuple(W(b, 0.5) for b in list(Block)[: MAX_BLOCKS + 1])},
        {"blocks": (W(Block.MOM_6_1, 0.0),)},
        {"blocks": (W(Block.MOM_6_1, 1.0), W(Block.MOM_6_1, 0.5))},
        {"top_n": MIN_TOP_N - 1},
        {"top_n": 21},
        {"buffer_rank": 19},
        {"buffer_rank": MAX_BUFFER_RANK + 1},
        {"filters": (Filter.ABOVE_DMA200, Filter.ABOVE_DMA200)},
        {"name": " "},
        {"idea": "x" * 501},
    ],
)
def test_invalid_specs_raise(change: dict[str, object]) -> None:
    with pytest.raises(InvalidModelError):
        replace(low_vol_momentum(), **change)


def test_weight_bounds() -> None:
    with pytest.raises(InvalidModelError):
        W(Block.MOM_6_1, 1.5)


def test_grouped_spec_needs_every_group_and_no_top_level_blocks() -> None:
    calm = (W(Block.MOM_6_1, 1.0),)
    wild = (W(Block.MOM_6_1, 1.0), W(Block.VOL_60, -1.0))
    ok = StrategySpec(
        name="Vol groups",
        idea="be stricter on volatile stocks",
        blocks=(),
        group_by=GroupBy.VOL_BUCKET,
        group_weights=(("low", calm), ("mid", calm), ("high", wild)),
    )
    assert groups_of(GroupBy.VOL_BUCKET) == ("low", "mid", "high")
    assert groups_of(GroupBy.REGIME) == ("bullish", "neutral", "bearish")
    with pytest.raises(InvalidModelError):
        replace(ok, group_weights=(("low", calm), ("high", wild)))  # "mid" missing
    with pytest.raises(InvalidModelError):
        replace(ok, blocks=calm)  # grouped specs score per group only
    with pytest.raises(InvalidModelError):
        replace(ok, group_weights=(*ok.group_weights, ("extra", calm)))
    with pytest.raises(InvalidModelError):
        replace(low_vol_momentum(), group_weights=(("low", calm),))  # not grouped


def test_hash_ignores_name_and_order_of_filters() -> None:
    a = low_vol_momentum()
    b = replace(a, name="Another name", idea="same rules, new words")
    assert spec_hash(a) == spec_hash(b)
    assert len(spec_hash(a)) == 16
    c = replace(a, blocks=(W(Block.MOM_6_1, 1.0), W(Block.VOL_60, -0.4)))
    assert spec_hash(c) != spec_hash(a)
    two = replace(a, filters=(Filter.ABOVE_DMA200, Filter.NO_RESULTS_10D))
    swapped = replace(a, filters=(Filter.NO_RESULTS_10D, Filter.ABOVE_DMA200))
    assert spec_hash(two) == spec_hash(swapped)


def test_dict_round_trip_and_bad_input() -> None:
    a = low_vol_momentum()
    assert spec_from_dict(spec_to_dict(a)) == a
    data = spec_to_dict(a)
    data["blocks"] = [{"block": "not_a_block", "weight": 1.0}]
    with pytest.raises(InvalidModelError):
        spec_from_dict(data)
    with pytest.raises(InvalidModelError):
        spec_from_dict({"name": "x"})


def test_exit_and_size_rules() -> None:
    v2 = momentum_v2_spec()
    assert spec_hash(v2) == "8e8de0ebcdaa4701"  # unchanged by the new optional fields
    rules = replace(v2, stop_pct=0.2, hold_months=2, size_mode=SizeMode.INVERSE_VOL)
    assert spec_hash(rules) != spec_hash(v2)
    assert spec_from_dict(spec_to_dict(rules)) == rules
    for bad in ({"stop_pct": 0.05}, {"stop_pct": 0.5}, {"hold_months": 4}, {"hold_months": 0}):
        with pytest.raises(InvalidModelError):
            replace(v2, **bad)
