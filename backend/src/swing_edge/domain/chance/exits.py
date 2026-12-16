"""v3 exit rules: stop, goal in R, time stop (ADR 0011). Pure; rupees are Decimal.

Same daily-bar order as `risk/exits.py`: stop first (worse outcome), then target. A gap
past a level fills at the open. The time stop sells at the open of the bar after
`max_days` held bars, when neither level was hit.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.risk.exits import ExitKind, exit_fill
from swing_edge.domain.risk.money import to_rupees

# ADR 0011 (user, 2026-12-15): v3 may test stops of 8-15% below entry; v3 only.
MIN_STOP_PCT, MAX_STOP_PCT = Decimal("0.08"), Decimal("0.15")
# ADR 0016 (user, 2026-12-16): every trade has a 2R profit target and a 2-3 week hold
# (10-15 trading days). Was goal 1-5R and 3-60 days.
MIN_GOAL_R, MAX_GOAL_R = Decimal("2"), Decimal("2")
MIN_HOLD_DAYS, MAX_HOLD_DAYS = 10, 15
# ASSUMPTION: after 10 trading days without a bar, sell at the last close (v2 also sells a
# vanished stock at its last known close).
STALE_DAYS = 10


class ChanceExit(StrEnum):
    STOP = "stop"
    TARGET = "target"
    TIME = "time"
    NO_DATA = "no_data"  # no bars any more (renamed, delisted, suspended)


@dataclass(frozen=True, slots=True)
class ExitRule:
    stop_pct: Decimal
    goal_r: Decimal
    max_days: int

    def __post_init__(self) -> None:
        if not MIN_STOP_PCT <= self.stop_pct <= MAX_STOP_PCT:
            raise InvalidModelError(f"stop_pct {self.stop_pct} outside 0.08-0.15 (ADR 0011)")
        if not MIN_GOAL_R <= self.goal_r <= MAX_GOAL_R:
            raise InvalidModelError(f"goal_r {self.goal_r} is not 2 (ADR 0016)")
        if not MIN_HOLD_DAYS <= self.max_days <= MAX_HOLD_DAYS:
            raise InvalidModelError(
                f"max_days {self.max_days} outside 10-15 trading days (ADR 0016)"
            )


@dataclass(frozen=True, slots=True)
class ExitLevels:
    stop: Decimal
    target: Decimal


def exit_levels(entry: Decimal, rule: ExitRule) -> ExitLevels:
    """Stop `stop_pct` below the fill; target `goal_r` times that risk above it."""
    stop = to_rupees(entry * (1 - rule.stop_pct))
    return ExitLevels(stop=stop, target=to_rupees(entry + rule.goal_r * (entry - stop)))


def exit_on_bar(
    open_: Decimal,
    high: Decimal,
    low: Decimal,
    levels: ExitLevels,
    *,
    days_held: int,
    rule: ExitRule,
) -> tuple[ChanceExit, Decimal] | None:
    """Exit and fill price on this bar, or None to keep holding.

    `days_held` counts full bars held before this one (the fill day's bar counts as 1).
    """
    if days_held >= rule.max_days:
        return ChanceExit.TIME, open_
    hit = exit_fill(open_, high, low, levels.stop, levels.target)
    if hit is None:
        return None
    kind, price = hit
    return (ChanceExit.STOP if kind is ExitKind.STOP else ChanceExit.TARGET), price
