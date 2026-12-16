from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.ai.plan import (
    MAX_STOP_PCT,
    MAX_WEIGHT,
    MIN_WEIGHT,
    AiPlan,
    Entry,
    PlanLine,
    build_plan_prompt,
    plan_text,
    stop_price,
    target_price,
)
from tests.unit.domain.ai.test_picks import facts

D = date(2026, 12, 31)


def buy(symbol: str, weight: float = 0.2, stop: float = 0.15, hold: int = 2) -> PlanLine:
    return PlanLine(symbol, Entry.NEXT_OPEN, weight, stop, hold, "steady trend")


def test_valid_plan_and_cash_left() -> None:
    plan = AiPlan(
        D,
        "bullish",
        (buy("A", 0.3), buy("B", 0.25), PlanLine("C", Entry.SKIP, 0.0, None, None, "results")),
        "m",
        "h",
    )
    assert plan.invested == pytest.approx(0.55) and plan.cash == pytest.approx(0.45)
    assert [line.symbol for line in plan.buys] == ["A", "B"]


@pytest.mark.parametrize(
    "line",
    [
        lambda: buy("A", weight=MIN_WEIGHT - 0.01),
        lambda: buy("A", weight=MAX_WEIGHT + 0.01),
        lambda: buy("A", stop=0.09),
        lambda: buy("A", stop=MAX_STOP_PCT + 0.01),
        lambda: buy("A", hold=1),
        lambda: buy("A", hold=4),
        lambda: PlanLine("A", Entry.NEXT_OPEN, 0.2, None, 2, "no stop"),
        lambda: PlanLine("A", Entry.SKIP, 0.1, None, None, "skip with money"),
    ],
)
def test_out_of_bounds_lines_rejected(line) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(InvalidModelError):
        line()


def test_plan_totals_and_duplicates() -> None:
    with pytest.raises(InvalidModelError, match="100%"):
        AiPlan(D, None, tuple(buy(s, 0.3) for s in "ABCD"), "m", "h")  # 120%
    with pytest.raises(InvalidModelError, match="twice"):
        AiPlan(D, None, (buy("A"), buy("A")), "m", "h")


def test_stop_price_by_formula() -> None:
    assert stop_price(Decimal("500.00"), 0.15) == Decimal("425.00")
    assert stop_price(Decimal("123.45"), 0.2) == Decimal("98.75")  # rounded down to a 5-paise tick


def test_target_is_two_times_the_stop_distance_by_formula() -> None:
    # stop 15% below 500 is 425, a distance of 75, so the target is 500 + 150
    assert target_price(Decimal("500.00"), 0.15) == Decimal("650.00")
    assert target_price(Decimal("123.45"), 0.2) == Decimal(
        "172.85"
    )  # 123.45 + 2 x 24.70, on the tick


def test_prompt_states_the_limits_and_text_says_untested() -> None:
    p = build_plan_prompt(D, "bullish", [facts("ABC", 1)], 5)
    for words in (
        "5% to 30%",
        "10% to 25%",
        "2 to 3 weeks",
        '"next_open" or "skip"',
        "at most 100%",
    ):
        assert words in p
    assert "price target" in p and "ABC | rank 1" in p
    plan = AiPlan(
        D,
        "bullish",
        (
            buy("ABC", 0.3, 0.2, 2),
            PlanLine("XYZ", Entry.SKIP, 0.0, None, None, "results in 3 days"),
        ),
        "ollama:x",
        "h",
    )
    text = plan_text(plan)
    assert text.startswith("AI full plan for 2026-12-31 (UNTESTED")
    assert (
        "ABC: buy at the next open, 30% of the money, stop 20% below the buy price, hold 2 weeks"
        in text
    )
    assert "XYZ: skip (results in 3 days)" in text and "70% stays in cash" not in text
    assert "Cash: 70%" in text
    assert replace(plan, lines=()).cash == 1.0
