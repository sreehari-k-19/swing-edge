"""Composite scores for lab specs (ADR 0007, research only). Pure.

On each day: z-score every block across that day's universe (within the stock's group
when the spec is grouped), take the weighted sum, then drop stocks a filter rejects.
Every block uses data known at that day's close only.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from swing_edge.core.errors import MissingDataError
from swing_edge.domain.ai.dataset import DatasetInputs, stock_feature_panels
from swing_edge.domain.lab.spec import (
    Block,
    Filter,
    GroupBy,
    MarketGuard,
    StrategySpec,
    WeightedBlock,
)
from swing_edge.domain.portfolio.momentum import MomentumParams

MIN_GROUP_SIZE = 50  # ADR 0007 (L0): a smaller group is scored against the whole universe
VOL_FILTER_PCTL = 0.8  # VOL_BELOW_80PCTL keeps the calmest 80%
TERCILE = 1 / 3


@dataclass(frozen=True, slots=True)
class LabInputs:
    base: DatasetInputs
    news_mood: pd.DataFrame | None = None  # date x symbol, 30-day mean FinBERT score
    results_soon: pd.DataFrame | None = None  # date x symbol, results known within 10 days
    pump: pd.DataFrame | None = None  # date x symbol, pump pattern within 20 days (L9)
    adx: pd.DataFrame | None = None  # date x symbol, ADX 14 (C5)
    obv_trend: pd.DataFrame | None = None  # date x symbol, 60-day net volume flow (C5)


def composite_scores(spec: StrategySpec, inputs: LabInputs, params: MomentumParams) -> pd.DataFrame:
    """Date x symbol score; NaN = not ranked (not in the universe, filtered, missing data)."""
    members = _member_mask(inputs.base)
    features = stock_feature_panels(inputs.base, params)
    panels = _panels(spec, inputs, features)
    if spec.group_by is GroupBy.NONE:
        scores = _weighted(spec.blocks, panels, members)
    elif spec.group_by is GroupBy.VOL_BUCKET:
        scores = _by_vol_bucket(spec, panels, members, _buckets(features["vol_60"], members))
    else:
        scores = _by_regime(spec, panels, members, inputs.base.regime)
    return scores.where(_filter_mask(spec, inputs, features, members))


def vol_buckets(inputs: LabInputs, params: MomentumParams) -> pd.DataFrame:
    """'low' / 'mid' / 'high' tercile of 60-day volatility within each day's universe."""
    vol = stock_feature_panels(inputs.base, params)["vol_60"]
    return _buckets(vol, _member_mask(inputs.base))


def _buckets(vol: pd.DataFrame, members: pd.DataFrame) -> pd.DataFrame:
    pct = vol.where(members).rank(axis=1, pct=True)
    labels = np.select(
        [pct <= TERCILE, pct <= 2 * TERCILE, pct > 2 * TERCILE], ["low", "mid", "high"], default=""
    )
    return pd.DataFrame(labels, index=vol.index, columns=vol.columns).replace("", np.nan)


def _member_mask(base: DatasetInputs) -> pd.DataFrame:
    cols = list(base.closes.columns)
    mask = pd.DataFrame(False, index=base.closes.index, columns=cols)
    known = set(cols)
    for day, members in base.universe.items():
        if day in mask.index:
            mask.loc[day, [s for s in members if s in known]] = True
    return mask


def _panels(
    spec: StrategySpec, inputs: LabInputs, features: Mapping[str, pd.DataFrame]
) -> dict[Block, pd.DataFrame]:
    used = {b.block for b in spec.blocks} | {b.block for _, bs in spec.group_weights for b in bs}
    out: dict[Block, pd.DataFrame] = {}
    for block in used:
        if block is Block.NEWS_MOOD_30D:
            if inputs.news_mood is None:
                raise MissingDataError("news mood panel not loaded (NEWS_MOOD_30D)")
            out[block] = inputs.news_mood.reindex_like(inputs.base.closes)
        elif block is Block.ADX_14:
            out[block] = _required(inputs.adx, "ADX_14", inputs)
        elif block is Block.OBV_TREND_60:
            out[block] = _required(inputs.obv_trend, "OBV_TREND_60", inputs)
        else:
            out[block] = features[block.value]
    return out


def _required(panel: pd.DataFrame | None, name: str, inputs: LabInputs) -> pd.DataFrame:
    if panel is None:
        raise MissingDataError(f"{name} panel not loaded (needs high, low and volume bars)")
    return panel.reindex_like(inputs.base.closes)


def _zscore(x: pd.DataFrame, where: pd.DataFrame) -> pd.DataFrame:
    x = x.where(where)
    std = x.std(axis=1, ddof=0).replace(0.0, np.nan)
    return x.sub(x.mean(axis=1), axis=0).div(std, axis=0)


def _weighted(
    blocks: tuple[WeightedBlock, ...], panels: Mapping[Block, pd.DataFrame], where: pd.DataFrame
) -> pd.DataFrame:
    total: pd.DataFrame | None = None
    for b in blocks:
        if b.weight == 0:
            continue
        part = _zscore(panels[b.block], where) * b.weight
        total = part if total is None else total + part  # NaN in any block: not ranked
    assert total is not None  # spec validation: not all weights are zero
    return total


def _by_vol_bucket(
    spec: StrategySpec,
    panels: Mapping[Block, pd.DataFrame],
    members: pd.DataFrame,
    buckets: pd.DataFrame,
) -> pd.DataFrame:
    out = pd.DataFrame(np.nan, index=members.index, columns=members.columns)
    for group, blocks in spec.group_weights:
        in_group = members & (buckets == group)
        big = in_group.sum(axis=1) >= MIN_GROUP_SIZE
        where = in_group.where(big, members, axis=0)  # small group: z across the universe
        out = out.where(~in_group, _weighted(blocks, panels, where))
    return out


def _by_regime(
    spec: StrategySpec,
    panels: Mapping[Block, pd.DataFrame],
    members: pd.DataFrame,
    regime: Mapping[date, str | None],
) -> pd.DataFrame:
    out = pd.DataFrame(np.nan, index=members.index, columns=members.columns)
    day_regime = pd.Series([regime.get(d) for d in members.index], index=members.index)
    for group, blocks in spec.group_weights:
        rows = day_regime == group
        out.loc[rows] = _weighted(blocks, panels, members).loc[rows]
    return out


def _filter_mask(
    spec: StrategySpec,
    inputs: LabInputs,
    features: Mapping[str, pd.DataFrame],
    members: pd.DataFrame,
) -> pd.DataFrame:
    keep = pd.DataFrame(True, index=members.index, columns=members.columns)
    for f in spec.filters:
        if f is Filter.ABOVE_DMA200:
            keep &= features["dist_dma200"] > 0
        elif f is Filter.VOL_BELOW_80PCTL:
            keep &= features["vol_60"].where(members).rank(axis=1, pct=True) <= VOL_FILTER_PCTL
        elif f is Filter.NO_PUMP:
            if inputs.pump is None:
                raise MissingDataError("pump panel not loaded (NO_PUMP)")
            keep &= ~inputs.pump.reindex_like(members).fillna(False).astype(bool)
        else:
            if inputs.results_soon is None:
                raise MissingDataError("results-soon panel not loaded (NO_RESULTS_10D)")
            soon = inputs.results_soon.reindex_like(members).fillna(False).astype(bool)
            keep &= ~soon
    return keep


# L9 thresholds (set once in advance, ADR 0009 / user 2026-12-14; never tuned to pass)
PUMP_JUMP = 0.10  # one-day rise of more than 10%
PUMP_VOLUME_X = 3.0  # volume above 3x its previous 20-day average
PUMP_LOW_DELIVERY = 30.0  # delivery below 30% of traded quantity (data is in percent)
PUMP_LOOKBACK = 20  # trading days a pump day keeps a stock out
BREADTH_MIN = 0.5  # MarketGuard.BREADTH: under half the universe above its 200-day average
VIX_RISE = 0.20  # MarketGuard.VIX_RISING: VIX up more than 20%...
VIX_DAYS = 10  # ...over 10 trading days


def pump_flags(
    closes: pd.DataFrame, volumes: pd.DataFrame, delivery_pct: pd.DataFrame
) -> pd.DataFrame:
    """True where a pump day (jump + volume burst + low delivery) fell in the last 20 days.

    A day with no delivery data cannot be confirmed as a pump and is not flagged.
    """
    jump = closes.pct_change(fill_method=None) > PUMP_JUMP
    burst = volumes > PUMP_VOLUME_X * volumes.shift(1).rolling(20).mean()
    low = delivery_pct.reindex_like(closes) < PUMP_LOW_DELIVERY
    day = (jump & burst & low).astype(float)
    return day.rolling(PUMP_LOOKBACK, min_periods=1).max().fillna(0.0) > 0


def guard_days(guard: MarketGuard, inputs: LabInputs) -> frozenset[date]:
    """Extra no-new-buys days for `guard` (data up to each close only)."""
    base = inputs.base
    if guard is MarketGuard.NONE:
        return frozenset()
    if guard is MarketGuard.BREADTH:
        members = _member_mask(base)
        dma = base.closes.rolling(200).mean()
        known = dma.notna() & members
        above = (base.closes > dma) & known
        share = above.sum(axis=1) / known.sum(axis=1).replace(0, np.nan)
        return frozenset(
            d for d, v in zip(base.closes.index, share.tolist(), strict=True) if v < BREADTH_MIN
        )
    vix = base.vix.reindex(base.closes.index).ffill()
    rise = vix / vix.shift(VIX_DAYS) - 1
    return frozenset(
        d for d, v in zip(base.closes.index, rise.tolist(), strict=True) if v > VIX_RISE
    )
