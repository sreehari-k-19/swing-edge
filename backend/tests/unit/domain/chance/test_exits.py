"""v3 exit rules (ADR 0011): stop 8-15%, goal in R, time stop; gaps fill at the open."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.chance.exits import ChanceExit, ExitRule, exit_levels, exit_on_bar

D = Decimal
RULE = ExitRule(stop_pct=D("0.10"), goal_r=D("2"), max_days=15)


def test_levels_from_entry() -> None:
    lv = exit_levels(D("100"), RULE)
    assert (lv.stop, lv.target) == (D("90.00"), D("120.00"))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"stop_pct": D("0.07")},
        {"stop_pct": D("0.16")},
        {"goal_r": D("1.9")},
        {"goal_r": D("2.1")},
        {"max_days": 9},
        {"max_days": 16},
    ],
)
def test_rule_bounds(kwargs: dict[str, object]) -> None:
    base: dict[str, object] = {"stop_pct": D("0.10"), "goal_r": D("2"), "max_days": 15}
    with pytest.raises(InvalidModelError):
        ExitRule(**(base | kwargs))  # type: ignore[arg-type]


def test_gap_below_stop_fills_at_open() -> None:
    lv = exit_levels(D("100"), RULE)
    assert exit_on_bar(D("85"), D("88"), D("84"), lv, days_held=3, rule=RULE) == (
        ChanceExit.STOP,
        D("85"),
    )


def test_stop_beats_target_on_same_bar() -> None:
    lv = exit_levels(D("100"), RULE)
    hit = exit_on_bar(D("100"), D("125"), D("89"), lv, days_held=3, rule=RULE)
    assert hit == (ChanceExit.STOP, D("90.00"))


def test_target_hit() -> None:
    lv = exit_levels(D("100"), RULE)
    hit = exit_on_bar(D("110"), D("121"), D("109"), lv, days_held=3, rule=RULE)
    assert hit == (ChanceExit.TARGET, D("120.00"))


def test_time_stop_sells_at_open_after_max_days() -> None:
    lv = exit_levels(D("100"), RULE)
    assert exit_on_bar(D("101"), D("103"), D("99"), lv, days_held=14, rule=RULE) is None
    hit = exit_on_bar(D("101"), D("103"), D("99"), lv, days_held=15, rule=RULE)
    assert hit == (ChanceExit.TIME, D("101"))


@given(
    entry=st.decimals(D("10"), D("10000"), places=2),
    pct=st.decimals(D("0.08"), D("0.15"), places=3),
    r=st.just(D("2")),
)
def test_levels_props(entry: Decimal, pct: Decimal, r: Decimal) -> None:
    rule = ExitRule(stop_pct=pct, goal_r=r, max_days=15)
    lv = exit_levels(entry, rule)
    assert lv.stop < entry < lv.target
    assert entry - lv.stop <= entry * D("0.15") + D("0.01")


@given(
    o=st.decimals(D("50"), D("150"), places=2),
    up=st.decimals(D("0"), D("30"), places=2),
    down=st.decimals(D("0"), D("30"), places=2),
)
def test_fill_never_better_than_level(o: Decimal, up: Decimal, down: Decimal) -> None:
    lv = exit_levels(D("100"), RULE)
    hit = exit_on_bar(o, o + up, o - down, lv, days_held=1, rule=RULE)
    if hit is None:
        return
    kind, price = hit
    assert o - down <= price <= o + up
    if kind is ChanceExit.STOP:
        assert price <= lv.stop
    if kind is ChanceExit.TARGET:
        assert price >= lv.target
