"""AI full trade plan (ADR 0009 option C): untested, separate list, hard limits. Pure.

The AI may set, per stock: buy at the next open or skip, a weight, a stop as a % below
the buy price and a hold in months, all inside fixed limits. The stop price itself is
always computed by formula from the actual fill. Never price targets, never orders.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, Decimal
from enum import StrEnum

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.ai.picks import N_PICKS, PickFacts, fact_line

# ADR 0009 option C limits (user approved 2026-12-13)
MIN_WEIGHT, MAX_WEIGHT = 0.05, 0.30
MAX_INVESTED = 1.0
MIN_STOP_PCT, MAX_STOP_PCT = 0.10, 0.25
MIN_HOLD, MAX_HOLD = 1, 3
TICK = Decimal("0.05")  # NSE price step
_EPS = 1e-9


class Entry(StrEnum):
    NEXT_OPEN = "next_open"
    SKIP = "skip"  # limit-price entries wait for the live price API (ADR 0009)


@dataclass(frozen=True, slots=True)
class PlanLine:
    symbol: str
    entry: Entry
    weight: float  # share of the money put in; 0 for skip
    stop_pct: float | None  # below the buy price; None for skip
    hold_months: int | None  # None for skip
    why: str

    def __post_init__(self) -> None:
        if self.entry is Entry.SKIP:
            if self.weight != 0 or self.stop_pct is not None or self.hold_months is not None:
                raise InvalidModelError(f"{self.symbol}: a skip has no weight, stop or hold")
            return
        if not MIN_WEIGHT - _EPS <= self.weight <= MAX_WEIGHT + _EPS:
            raise InvalidModelError(f"{self.symbol}: weight {self.weight} outside 5%-30%")
        if self.stop_pct is None or not MIN_STOP_PCT - _EPS <= self.stop_pct <= MAX_STOP_PCT + _EPS:
            raise InvalidModelError(f"{self.symbol}: stop {self.stop_pct} outside 10%-25%")
        if self.hold_months is None or not MIN_HOLD <= self.hold_months <= MAX_HOLD:
            raise InvalidModelError(f"{self.symbol}: hold {self.hold_months} outside 1-3 months")


@dataclass(frozen=True, slots=True)
class AiPlan:
    as_of: date
    regime: str | None
    lines: tuple[PlanLine, ...]
    model: str
    prompt_hash: str

    def __post_init__(self) -> None:
        symbols = [line.symbol for line in self.lines]
        if len(set(symbols)) != len(symbols):
            raise InvalidModelError(f"{self.as_of}: a stock is in the plan twice: {symbols}")
        if self.invested > MAX_INVESTED + _EPS:
            raise InvalidModelError(f"{self.as_of}: plan invests {self.invested:.0%}, over 100%")

    @property
    def buys(self) -> tuple[PlanLine, ...]:
        return tuple(line for line in self.lines if line.entry is Entry.NEXT_OPEN)

    @property
    def invested(self) -> float:
        return sum(line.weight for line in self.buys)

    @property
    def cash(self) -> float:
        return max(0.0, 1.0 - self.invested)


def stop_price(fill: Decimal, stop_pct: float) -> Decimal:
    """The stop level from the actual fill price, rounded down to the price step."""
    raw = fill * (Decimal(1) - Decimal(str(stop_pct)))
    return (raw / TICK).to_integral_value(rounding=ROUND_DOWN) * TICK


_PLAN_RULES = """Rules:
- Choose only from the stocks listed below. Use only these facts, no outside knowledge.
- For each stock you include, say "next_open" or "skip" as the entry.
- For "next_open": a weight from 5% to 30% of the money, a stop from 10% to 25% below
  the buy price, and a hold of 1 to 3 months. All weights together at most 100%; the
  rest stays in cash. For "skip": no weight, stop or hold.
- Never give a price target, a stop price or a quantity: those are worked out by formula.
- Give a short reason for each line. Answer with JSON only, matching the schema given."""


def build_plan_prompt(
    as_of: date, regime: str | None, pool: Sequence[PickFacts], n: int = N_PICKS
) -> str:
    lines = [
        "You help a personal research tool for NSE stocks. A human checks every line.",
        f"Date: {as_of.isoformat()}. Market regime: {regime or 'unknown'}.",
        f"Make a plan of up to {min(n, len(pool))} stocks for about one to three months.",
        _PLAN_RULES,
        "",
        f"Stocks ({len(pool)}, momentum rank order):",
    ]
    lines += [fact_line(f) for f in sorted(pool, key=lambda f: f.rank)]
    return "\n".join(lines)


def plan_text(plan: AiPlan) -> str:
    """Telegram / CLI text; says plainly that it is untested."""
    lines = [
        f"AI full plan for {plan.as_of} (UNTESTED - check every line yourself; model {plan.model})"
    ]
    for line in plan.lines:
        if line.entry is Entry.SKIP:
            lines.append(f"- {line.symbol}: skip ({line.why})")
            continue
        lines.append(
            f"- {line.symbol}: buy at the next open, {line.weight:.0%} of the money, stop "
            f"{line.stop_pct:.0%} below the buy price, hold {line.hold_months} month"
            f"{'' if line.hold_months == 1 else 's'} ({line.why})"
        )
    lines.append(f"Cash: {plan.cash:.0%}. Stop prices are set by formula from the actual fill.")
    lines.append("AI text can be wrong. Not tested on history. Paper trading only.")
    return "\n".join(lines)
