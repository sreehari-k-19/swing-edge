"""v3 strategy spec (ADR 0011): the typed form the lab tests. Pure.

A spec picks triggers and exit numbers inside fixed bounds. The hash covers rules only, so
the same rules under a new name count as the same trial (as ADR 0007).
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from enum import StrEnum
from typing import Any

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.chance.exits import (
    MAX_GOAL_R,
    MAX_HOLD_DAYS,
    MAX_STOP_PCT,
    MIN_GOAL_R,
    MIN_HOLD_DAYS,
    MIN_STOP_PCT,
    ExitRule,
)
from swing_edge.domain.chance.triggers import (
    BREAKOUT_LOOKBACK,
    BREAKOUT_VOLUME_MULT,
    LEADER_TOP_K,
    LOOKBACK_RANGE,
    MA_DAYS_RANGE,
    MAX_TOP_K,
    PULLBACK_MA_DAYS,
    VOLUME_MULT_RANGE,
    BreakoutVolume,
    PullbackTurn,
)

KIND = "chance"
MAX_NAME = 60
STABILITY_STEP = 0.20  # spec: results must hold when settings move by +/-20%


class Trigger(StrEnum):
    BREAKOUT = "breakout_volume"
    PULLBACK = "pullback_turn"


@dataclass(frozen=True, slots=True)
class ChanceSpec:
    name: str
    idea: str = ""
    triggers: tuple[Trigger, ...] = (Trigger.BREAKOUT, Trigger.PULLBACK)
    breakout_lookback: int = BREAKOUT_LOOKBACK
    volume_mult: float = BREAKOUT_VOLUME_MULT
    pullback_ma_days: int = PULLBACK_MA_DAYS
    stop_pct: Decimal = Decimal("0.10")
    goal_r: Decimal = Decimal(2)
    max_days: int = 15  # trading days: 3 weeks (ADR 0016)
    top_k: int = LEADER_TOP_K

    def __post_init__(self) -> None:
        if not self.name.strip() or len(self.name) > MAX_NAME:
            raise InvalidModelError(f"spec name must be 1-{MAX_NAME} characters")
        if not self.triggers or len(set(self.triggers)) != len(self.triggers):
            raise InvalidModelError("need at least one trigger, each listed once")
        if not 1 <= self.top_k <= MAX_TOP_K:
            raise InvalidModelError(f"top_k {self.top_k} outside 1-{MAX_TOP_K}")
        # The rule objects check their own bounds.
        self.breakout()
        self.pullback()
        self.exit_rule()

    def breakout(self) -> BreakoutVolume:
        return BreakoutVolume(self.breakout_lookback, self.volume_mult)

    def pullback(self) -> PullbackTurn:
        return PullbackTurn(self.pullback_ma_days)

    def exit_rule(self) -> ExitRule:
        return ExitRule(self.stop_pct, self.goal_r, self.max_days)


def baseline_spec() -> ChanceSpec:
    """The plan's v3 rules as written (docs/phase-v3-chance-swing.md)."""
    return ChanceSpec(name="v3 baseline", idea="leaders: breakout or pullback, 10% stop, 2R")


def spec_to_dict(spec: ChanceSpec) -> dict[str, Any]:
    return {
        "kind": KIND,
        "name": spec.name,
        "idea": spec.idea,
        "triggers": [t.value for t in spec.triggers],
        "breakout_lookback": spec.breakout_lookback,
        "volume_mult": spec.volume_mult,
        "pullback_ma_days": spec.pullback_ma_days,
        "stop_pct": str(spec.stop_pct),
        "goal_r": str(spec.goal_r),
        "max_days": spec.max_days,
        "top_k": spec.top_k,
    }


def spec_from_dict(data: Mapping[str, Any]) -> ChanceSpec:
    """Build and validate a spec from a saved file. Raises `InvalidModelError`."""
    known = set(spec_to_dict(baseline_spec()))
    unknown = sorted(set(data) - known)
    if data.get("kind") != KIND or unknown:
        raise InvalidModelError(f"not a v3 spec (kind must be '{KIND}', unknown keys {unknown})")
    base = baseline_spec()
    try:
        return ChanceSpec(
            name=str(data["name"]),
            idea=str(data.get("idea", "")),
            triggers=tuple(Trigger(t) for t in data.get("triggers", base.triggers)),
            breakout_lookback=int(data.get("breakout_lookback", base.breakout_lookback)),
            volume_mult=float(data.get("volume_mult", base.volume_mult)),
            pullback_ma_days=int(data.get("pullback_ma_days", base.pullback_ma_days)),
            stop_pct=Decimal(str(data.get("stop_pct", base.stop_pct))),
            goal_r=Decimal(str(data.get("goal_r", base.goal_r))),
            max_days=int(data.get("max_days", base.max_days)),
            top_k=int(data.get("top_k", base.top_k)),
        )
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise InvalidModelError(f"bad v3 spec: {exc}") from exc


def spec_hash(spec: ChanceSpec) -> str:
    rules = {k: v for k, v in spec_to_dict(spec).items() if k not in ("name", "idea")}
    rules["triggers"] = sorted(rules["triggers"])
    rules["stop_pct"], rules["goal_r"] = float(spec.stop_pct), float(spec.goal_r)
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()[:16]


def _clamp[T: (int, float, Decimal)](value: T, low: T, high: T) -> T:
    return max(low, min(high, value))


def spec_variants(spec: ChanceSpec) -> dict[str, ChanceSpec]:
    """Base plus trigger lookback, stop, goal and time stop moved -/+20%, one at a time."""
    out: dict[str, ChanceSpec] = {"base": spec}
    seen = {spec_hash(spec)}
    for step, label in ((-STABILITY_STEP, "-20%"), (STABILITY_STEP, "+20%")):
        for name, variant in _moved(spec, 1 + step).items():
            key = spec_hash(variant)
            if key not in seen:
                seen.add(key)
                out[f"{name} {label}"] = variant
    return out


def _moved(spec: ChanceSpec, factor: float) -> dict[str, ChanceSpec]:
    pct = Decimal(str(round(factor, 2)))
    stop = _clamp(spec.stop_pct * pct, MIN_STOP_PCT, MAX_STOP_PCT)
    goal = _clamp(spec.goal_r * pct, MIN_GOAL_R, MAX_GOAL_R)
    days = _clamp(round(spec.max_days * factor), MIN_HOLD_DAYS, MAX_HOLD_DAYS)
    out = {
        "stop": replace(spec, stop_pct=stop),
        "goal": replace(spec, goal_r=goal),
        "days": replace(spec, max_days=days),
    }
    if Trigger.BREAKOUT in spec.triggers:
        lookback = _clamp(round(spec.breakout_lookback * factor), *LOOKBACK_RANGE)
        volume = _clamp(round(spec.volume_mult * factor, 3), *VOLUME_MULT_RANGE)
        out["lookback"] = replace(spec, breakout_lookback=lookback)
        out["volume"] = replace(spec, volume_mult=volume)
    if Trigger.PULLBACK in spec.triggers:
        ma_days = _clamp(round(spec.pullback_ma_days * factor), *MA_DAYS_RANGE)
        out["ma"] = replace(spec, pullback_ma_days=ma_days)
    return out
