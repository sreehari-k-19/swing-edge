import math
from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from swing_edge.core.errors import MissingDataError
from swing_edge.domain.ai.dataset import DatasetInputs
from swing_edge.domain.lab.score import LabInputs, composite_scores, vol_buckets
from swing_edge.domain.lab.spec import (
    Block,
    Filter,
    GroupBy,
    StrategySpec,
    WeightedBlock,
    momentum_v2_spec,
)
from swing_edge.domain.portfolio.momentum import MomentumParams, momentum_scores

P = MomentumParams(lookback=40, skip=5, top_n=15, buffer_rank=20)
DAYS = [d for d in (date(2024, 1, 1) + timedelta(days=i) for i in range(420)) if d.weekday() < 5]
N = 60  # stocks


def lab_inputs(closes: pd.DataFrame | None = None, members: int = N) -> LabInputs:
    rng = np.random.default_rng(3)
    idx = pd.Index(DAYS)
    if closes is None:
        drift = rng.normal(0.0005, 0.001, N)
        vol = rng.uniform(0.005, 0.04, N)
        steps = rng.normal(drift, vol, (len(DAYS), N))
        closes = pd.DataFrame(
            100 * np.exp(np.cumsum(steps, axis=0)),
            index=idx,
            columns=[f"S{i:02d}" for i in range(N)],
        )
    names = list(closes.columns)[:members]
    base = DatasetInputs(
        closes=closes,
        opens=closes,
        turnover=closes * 1e5,
        universe={d: frozenset(names) for d in DAYS},
        regime={d: ("bullish" if i % 2 else "neutral") for i, d in enumerate(DAYS)},
        vix=pd.Series(15.0, index=idx),
        nifty=pd.Series(1000 * np.exp(np.cumsum(rng.normal(0, 0.01, len(DAYS)))), index=idx),
    )
    return LabInputs(base)


def spec(**kw: object) -> StrategySpec:
    return replace(momentum_v2_spec(), top_n=15, buffer_rank=20, **kw)  # type: ignore[arg-type]


def test_mom_only_spec_ranks_like_momentum() -> None:
    inp = lab_inputs()
    scores = composite_scores(spec(), inp, P)
    mom = momentum_scores(inp.base.closes, P)
    for t in DAYS[60::40]:
        a = scores.loc[t].dropna().sort_values(ascending=False).index.tolist()
        b = mom.loc[t].dropna().sort_values(ascending=False).index.tolist()
        assert a == b


def test_non_members_are_not_scored() -> None:
    inp = lab_inputs(members=40)
    row = composite_scores(spec(), inp, P).loc[DAYS[-1]]
    assert row[[f"S{i:02d}" for i in range(40, N)]].isna().all()


def test_no_look_ahead() -> None:
    inp = lab_inputs()
    t = DAYS[200]
    calm = spec(blocks=(WeightedBlock(Block.MOM_6_1, 1.0), WeightedBlock(Block.VOL_60, -0.5)))
    before = composite_scores(calm, inp, P).loc[t]
    future = inp.base.closes.copy()
    future.loc[future.index > t] *= 5.0
    after = composite_scores(calm, lab_inputs(closes=future), P).loc[t]
    pd.testing.assert_series_equal(before, after)


def test_filters_drop_stocks() -> None:
    inp = lab_inputs()
    t = DAYS[-1]
    plain = composite_scores(spec(), inp, P).loc[t].notna().sum()
    calm = composite_scores(spec(filters=(Filter.VOL_BELOW_80PCTL,)), inp, P).loc[t]
    assert calm.notna().sum() < plain
    trend = composite_scores(spec(filters=(Filter.ABOVE_DMA200,)), inp, P).loc[t]
    above = inp.base.closes.loc[t] > inp.base.closes.rolling(200).mean().loc[t]
    assert set(trend.dropna().index) <= set(above[above].index)


def test_results_filter_needs_its_panel() -> None:
    inp = lab_inputs()
    with pytest.raises(MissingDataError, match="results"):
        composite_scores(spec(filters=(Filter.NO_RESULTS_10D,)), inp, P)
    soon = pd.DataFrame(False, index=inp.base.closes.index, columns=inp.base.closes.columns)
    soon.loc[DAYS[-1], "S00"] = True
    row = composite_scores(
        spec(filters=(Filter.NO_RESULTS_10D,)), replace(inp, results_soon=soon), P
    ).loc[DAYS[-1]]
    assert math.isnan(row["S00"]) and row.drop("S00").notna().sum() > 0


def test_vol_buckets_are_terciles_and_small_groups_merge() -> None:
    inp = lab_inputs()
    buckets = vol_buckets(inp, P).loc[DAYS[-1]].dropna()
    counts = buckets.value_counts()
    assert set(counts.index) == {"low", "mid", "high"} and counts.max() - counts.min() <= 1
    wild_only = (WeightedBlock(Block.VOL_60, -1.0),)
    grouped = StrategySpec(
        name="g",
        idea="",
        blocks=(),
        group_by=GroupBy.VOL_BUCKET,
        group_weights=(
            ("low", (WeightedBlock(Block.MOM_6_1, 1.0),)),
            ("mid", (WeightedBlock(Block.MOM_6_1, 1.0),)),
            ("high", wild_only),
        ),
        top_n=15,
        buffer_rank=20,
    )
    row = composite_scores(grouped, inp, P).loc[DAYS[-1]]  # groups of 20 < 50: merged
    assert row.notna().sum() == len(buckets)


def test_regime_groups_pick_weights_by_day() -> None:
    inp = lab_inputs()
    by_regime = StrategySpec(
        name="r",
        idea="",
        blocks=(),
        group_by=GroupBy.REGIME,
        group_weights=(
            ("bullish", (WeightedBlock(Block.MOM_6_1, 1.0),)),
            ("neutral", (WeightedBlock(Block.MOM_6_1, -1.0),)),
            ("bearish", (WeightedBlock(Block.MOM_6_1, 1.0),)),
        ),
        top_n=15,
        buffer_rank=20,
    )
    scores = composite_scores(by_regime, inp, P)
    mom = momentum_scores(inp.base.closes, P)
    bull, neutral = DAYS[201], DAYS[200]  # odd index = bullish in the fixture
    assert scores.loc[bull].idxmax() == mom.loc[bull].idxmax()
    assert scores.loc[neutral].idxmax() == mom.loc[neutral].idxmin()


def test_news_block_needs_its_panel() -> None:
    inp = lab_inputs()
    news = spec(blocks=(WeightedBlock(Block.MOM_6_1, 1.0), WeightedBlock(Block.NEWS_MOOD_30D, 0.3)))
    with pytest.raises(MissingDataError, match="news"):
        composite_scores(news, inp, P)


@pytest.mark.parametrize(
    ("block", "field"), [(Block.ADX_14, "adx"), (Block.OBV_TREND_60, "obv_trend")]
)
def test_volume_blocks_need_their_panel_and_then_drive_the_ranking(
    block: Block, field: str
) -> None:
    inp = lab_inputs()
    only = spec(blocks=(WeightedBlock(block, 1.0),))
    with pytest.raises(MissingDataError, match="needs high, low and volume"):
        composite_scores(only, inp, P)
    closes = inp.base.closes
    ladder = pd.DataFrame(
        np.tile(np.arange(len(closes.columns), dtype=float), (len(closes), 1)),
        index=closes.index,
        columns=closes.columns,
    )  # a higher column number always has a higher value
    scores = composite_scores(only, replace(inp, **{field: ladder}), P)
    day = DAYS[-1]
    assert scores.loc[day].idxmax() == closes.columns[-1]
    assert scores.loc[day].idxmin() == closes.columns[0]
