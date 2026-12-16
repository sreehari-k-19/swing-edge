"""Strategy specs for the AI strategy lab (ADR 0007, research only). Pure.

A spec is a typed form: which tested score blocks to combine, with which weights, which
hard filters, and the portfolio size. An LLM may fill the form; no generated code runs.
The hash ignores the name and wording, so the same rules under a new name count as the
same trial.
"""

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.portfolio.momentum import BUFFER_RANK, TOP_N

# ADR 0007 limits (user approved at L0, 2026-12-13)
MIN_TOP_N = 15  # v2 proposal: hold 15-20
MAX_TOP_N = 20
MAX_BUFFER_RANK = 40
MAX_BLOCKS = 4
MAX_NAME = 60
MAX_IDEA = 500
# ADR 0009 option B: fixed-formula exit and size rules
MIN_STOP_PCT, MAX_STOP_PCT = 0.10, 0.30
MIN_TARGET_PCT, MAX_TARGET_PCT = 0.10, 0.80  # ADR 0016 research: take profit above the buy
MIN_HOLD_MONTHS, MAX_HOLD_MONTHS = 1, 3
MIN_REBALANCE_DAYS, MAX_REBALANCE_DAYS = 5, 30  # ADR 0016 research: trading days


class Block(StrEnum):
    """Score panels built from data known at the close of the rebalance day."""

    MOM_6_1 = "mom_6_1"  # 6-month return, skipping the last month (v2's score)
    MOM_12_1 = "mom_12_1"
    RET_3M = "ret_3m"
    DIST_HIGH_52W = "dist_high_52w"  # close / 52-week high - 1 (0 = at the high)
    DIST_DMA200 = "dist_dma200"
    VOL_60 = "vol_60"  # yearly volatility of daily returns
    MAXDD_6M = "maxdd_6m"  # worst drop in 6 months (negative)
    BETA_126 = "beta_126"
    NEWS_MOOD_30D = "news_mood_30d"  # mean FinBERT score of filings, 30 days
    ADX_14 = "adx_14"  # trend strength 0-100 (not direction); C5
    OBV_TREND_60 = "obv_trend_60"  # net volume flow over 60 days, -1 to +1; C5


class Filter(StrEnum):
    """Hard filters: a stock failing one is not ranked that month."""

    ABOVE_DMA200 = "above_dma200"
    VOL_BELOW_80PCTL = "vol_below_80pctl"  # drop the most volatile 20% of the universe
    NO_RESULTS_10D = "no_results_10d"  # no known results date in the next 10 days
    NO_PUMP = "no_pump"  # L9: no pump pattern (jump + volume burst + low delivery) in 20 days


class SizeMode(StrEnum):
    EQUAL = "equal"
    INVERSE_VOL = "inverse_vol"  # calmer stocks get more money (1 / 60-day volatility)


class MarketGuard(StrEnum):
    """L9: extra no-new-buys days on top of the v2 weak-market rule."""

    NONE = "none"
    BREADTH = "breadth"  # under half the universe above its 200-day average
    VIX_RISING = "vix_rising"  # India VIX up more than 20% in 10 trading days


class GroupBy(StrEnum):
    NONE = "none"
    VOL_BUCKET = "vol_bucket"  # terciles of 60-day volatility on the rebalance day
    REGIME = "regime"  # the market regime on the rebalance day


_GROUPS = {
    GroupBy.NONE: (),
    GroupBy.VOL_BUCKET: ("low", "mid", "high"),
    GroupBy.REGIME: ("bullish", "neutral", "bearish"),
}


def groups_of(group_by: GroupBy) -> tuple[str, ...]:
    return _GROUPS[group_by]


@dataclass(frozen=True, slots=True)
class WeightedBlock:
    block: Block
    weight: float  # in [-1, 1]; negative = lower is better

    def __post_init__(self) -> None:
        if not -1.0 <= self.weight <= 1.0:
            raise InvalidModelError(f"{self.block}: weight {self.weight} outside [-1, 1]")


@dataclass(frozen=True, slots=True)
class StrategySpec:
    name: str
    idea: str
    blocks: tuple[WeightedBlock, ...]
    filters: tuple[Filter, ...] = ()
    group_by: GroupBy = GroupBy.NONE
    group_weights: tuple[tuple[str, tuple[WeightedBlock, ...]], ...] = ()
    top_n: int = TOP_N
    buffer_rank: int = BUFFER_RANK
    stop_pct: float | None = None  # trailing stop below the high since buying
    target_pct: float | None = None  # sell after a close this far above the buy (research)
    hold_months: int = 1  # rebalance every N month-ends
    rebalance_days: int | None = None  # research: rebalance every N trading days instead
    size_mode: SizeMode = SizeMode.EQUAL
    market_guard: MarketGuard = MarketGuard.NONE

    def __post_init__(self) -> None:
        if not self.name.strip() or len(self.name) > MAX_NAME:
            raise InvalidModelError(f"spec name must be 1-{MAX_NAME} characters")
        if len(self.idea) > MAX_IDEA:
            raise InvalidModelError(f"idea longer than {MAX_IDEA} characters")
        if not MIN_TOP_N <= self.top_n <= MAX_TOP_N:
            raise InvalidModelError(f"top_n {self.top_n} outside {MIN_TOP_N}-{MAX_TOP_N}")
        if not self.top_n <= self.buffer_rank <= MAX_BUFFER_RANK:
            raise InvalidModelError(
                f"buffer_rank {self.buffer_rank} outside {self.top_n}-{MAX_BUFFER_RANK}"
            )
        if len(set(self.filters)) != len(self.filters):
            raise InvalidModelError("a filter is listed twice")
        if self.stop_pct is not None and not MIN_STOP_PCT <= self.stop_pct <= MAX_STOP_PCT:
            raise InvalidModelError(
                f"stop_pct {self.stop_pct} outside {MIN_STOP_PCT}-{MAX_STOP_PCT}"
            )
        if self.target_pct is not None and not MIN_TARGET_PCT <= self.target_pct <= MAX_TARGET_PCT:
            raise InvalidModelError(
                f"target_pct {self.target_pct} outside {MIN_TARGET_PCT}-{MAX_TARGET_PCT}"
            )
        if not MIN_HOLD_MONTHS <= self.hold_months <= MAX_HOLD_MONTHS:
            raise InvalidModelError(f"hold_months {self.hold_months} outside 1-3")
        days = self.rebalance_days
        if days is not None and not MIN_REBALANCE_DAYS <= days <= MAX_REBALANCE_DAYS:
            raise InvalidModelError(
                f"rebalance_days {days} outside {MIN_REBALANCE_DAYS}-{MAX_REBALANCE_DAYS}"
            )
        self._check_scoring()

    def _check_scoring(self) -> None:
        if self.group_by is GroupBy.NONE:
            if self.group_weights:
                raise InvalidModelError("group_weights given but group_by is none")
            _check_blocks(self.blocks, "spec")
            return
        if self.blocks:
            raise InvalidModelError("a grouped spec scores per group: leave blocks empty")
        given = [g for g, _ in self.group_weights]
        if sorted(given) != sorted(groups_of(self.group_by)):
            raise InvalidModelError(
                f"group_weights must cover exactly {groups_of(self.group_by)}, got {given}"
            )
        for group, blocks in self.group_weights:
            _check_blocks(blocks, f"group {group}")


def _check_blocks(blocks: tuple[WeightedBlock, ...], where: str) -> None:
    if not 1 <= len(blocks) <= MAX_BLOCKS:
        raise InvalidModelError(f"{where}: needs 1-{MAX_BLOCKS} blocks, got {len(blocks)}")
    if len({b.block for b in blocks}) != len(blocks):
        raise InvalidModelError(f"{where}: a block is listed twice")
    if all(b.weight == 0 for b in blocks):
        raise InvalidModelError(f"{where}: all weights are zero")


def momentum_v2_spec() -> StrategySpec:
    """Momentum v2 written as a spec (the lab baseline)."""
    return StrategySpec(
        name="Momentum v2",
        idea="baseline: monthly 6-1 momentum (ADR 0005)",
        blocks=(WeightedBlock(Block.MOM_6_1, 1.0),),
    )


def _blocks_dict(blocks: tuple[WeightedBlock, ...]) -> list[dict[str, Any]]:
    return [{"block": b.block.value, "weight": b.weight} for b in blocks]


def spec_to_dict(spec: StrategySpec) -> dict[str, Any]:
    return {
        "name": spec.name,
        "idea": spec.idea,
        "blocks": _blocks_dict(spec.blocks),
        "filters": [f.value for f in spec.filters],
        "group_by": spec.group_by.value,
        "group_weights": {g: _blocks_dict(b) for g, b in spec.group_weights},
        "top_n": spec.top_n,
        "buffer_rank": spec.buffer_rank,
    } | _rules_dict(spec)


def _rules_dict(spec: StrategySpec) -> dict[str, Any]:
    """Exit/size rules, only when not the default (keeps older spec hashes unchanged)."""
    out: dict[str, Any] = {}
    if spec.stop_pct is not None:
        out["stop_pct"] = spec.stop_pct
    if spec.target_pct is not None:
        out["target_pct"] = spec.target_pct
    if spec.hold_months != MIN_HOLD_MONTHS:
        out["hold_months"] = spec.hold_months
    if spec.rebalance_days is not None:
        out["rebalance_days"] = spec.rebalance_days
    if spec.size_mode is not SizeMode.EQUAL:
        out["size_mode"] = spec.size_mode.value
    if spec.market_guard is not MarketGuard.NONE:
        out["market_guard"] = spec.market_guard.value
    return out


def spec_from_dict(data: dict[str, Any]) -> StrategySpec:
    """Build and validate a spec from plain data (a saved file). Raises `InvalidModelError`."""
    try:
        return StrategySpec(
            name=str(data["name"]),
            idea=str(data.get("idea", "")),
            blocks=_blocks_from(data.get("blocks", [])),
            filters=tuple(Filter(f) for f in data.get("filters", [])),
            group_by=GroupBy(data.get("group_by", GroupBy.NONE.value)),
            group_weights=tuple(
                (str(g), _blocks_from(b)) for g, b in dict(data.get("group_weights", {})).items()
            ),
            top_n=int(data.get("top_n", TOP_N)),
            buffer_rank=int(data.get("buffer_rank", BUFFER_RANK)),
            stop_pct=float(data["stop_pct"]) if data.get("stop_pct") is not None else None,
            target_pct=float(data["target_pct"]) if data.get("target_pct") is not None else None,
            hold_months=int(data.get("hold_months", MIN_HOLD_MONTHS)),
            rebalance_days=(
                int(data["rebalance_days"]) if data.get("rebalance_days") is not None else None
            ),
            size_mode=SizeMode(data.get("size_mode", SizeMode.EQUAL.value)),
            market_guard=MarketGuard(data.get("market_guard", MarketGuard.NONE.value)),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidModelError(f"bad spec: {exc}") from exc


def _blocks_from(items: list[dict[str, Any]]) -> tuple[WeightedBlock, ...]:
    return tuple(WeightedBlock(Block(i["block"]), float(i["weight"])) for i in items)


def spec_hash(spec: StrategySpec) -> str:
    """Stable 16-hex key of the rules only (not name or idea); order-free where order is free."""
    rules = spec_to_dict(spec)
    del rules["name"], rules["idea"]
    rules["filters"] = sorted(rules["filters"])
    rules["blocks"] = sorted(rules["blocks"], key=lambda b: b["block"])
    rules["group_weights"] = {
        g: sorted(b, key=lambda x: x["block"]) for g, b in rules["group_weights"].items()
    }
    text = json.dumps(rules, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:16]
