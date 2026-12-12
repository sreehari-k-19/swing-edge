from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.risk.money import floor_quantity, to_decimal, to_rupees


def test_float_converts_without_artefacts() -> None:
    assert to_decimal(0.1) == Decimal("0.1")
    assert to_decimal(502.35) == Decimal("502.35")


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1.005", "1.01"), ("1.004", "1.00"), (2, "2.00"), (0.125, "0.13")],
)
def test_to_rupees_half_up(value: str | int | float, expected: str) -> None:
    assert to_rupees(value) == Decimal(expected)


@pytest.mark.parametrize(("value", "expected"), [("50.999", 50), (Decimal("0.5"), 0), (7, 7)])
def test_floor_quantity_rounds_down(value: str | Decimal | int, expected: int) -> None:
    assert floor_quantity(value) == expected


@pytest.mark.parametrize("bad", ["abc", float("inf"), float("nan"), "NaN"])
def test_rejects_non_numbers(bad: str | float) -> None:
    with pytest.raises(InvalidModelError):
        to_decimal(bad)


def test_negative_quantity_rejected() -> None:
    with pytest.raises(InvalidModelError):
        floor_quantity(-1)


@given(
    risk=st.decimals(min_value=1, max_value=1_000_000, places=2),
    per_share=st.decimals(min_value="0.05", max_value=10_000, places=2),
)
def test_sized_quantity_never_exceeds_risk(risk: Decimal, per_share: Decimal) -> None:
    qty = floor_quantity(risk / per_share)
    assert qty * per_share <= risk
    assert (qty + 1) * per_share > risk
