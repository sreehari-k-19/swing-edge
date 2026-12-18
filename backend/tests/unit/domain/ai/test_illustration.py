from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from swing_edge.domain.ai.illustration import EXAMPLE_CAPITAL, example_pnl, example_position


def test_shares_round_down_and_cost_is_shares_times_price() -> None:
    assert example_position(0.2, 2290.0) == (8, Decimal("18320.00"))  # 20,000 / 2,290 = 8.7
    assert example_position(0.05, 2290.0) == (2, Decimal("4580.00"))


def test_a_price_above_the_slice_buys_nothing() -> None:
    assert example_position(0.05, 9000.0) == (0, Decimal("0"))
    assert example_position(0.0, 100.0) == (0, Decimal("0"))
    assert example_position(0.2, 0.0) == (0, Decimal("0"))


@given(st.floats(0.01, 1.0), st.floats(1.0, 100000.0))
def test_never_spends_more_than_the_slice(weight: float, price: float) -> None:
    shares, cost = example_position(weight, price)
    assert shares >= 0 and cost <= EXAMPLE_CAPITAL * Decimal(str(weight)) + Decimal("0.01")


def test_example_pnl_is_shares_times_the_move() -> None:
    # 8 shares bought at 2,290 and sold at 2,400 gain 8 x 110 = 880 (before costs)
    assert example_pnl(0.2, 2290.0, 2400.0) == Decimal("880.00")
    assert example_pnl(0.2, 2290.0, 2200.0) == Decimal("-720.00")
    assert example_pnl(0.05, 9000.0, 9500.0) == Decimal("0.00")  # no shares, no profit
