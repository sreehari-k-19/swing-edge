from decimal import Decimal as D

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.risk.costs import CostModel, round_trip_costs
from swing_edge.domain.risk.settings import RiskSettings


def test_round_trip_costs_breakdown() -> None:
    # Buy 100 @ 500, sell 100 @ 540: buy value 50,000, sell value 54,000, turnover 1,04,000
    c = round_trip_costs(D(500), D(540), 100, CostModel())
    assert c.brokerage == D("0.00")
    assert c.stt == D("104.00")  # 0.1% of turnover
    assert c.exchange == D("3.09")  # 0.00297%
    assert c.sebi == D("0.10")
    assert c.stamp_duty == D("7.50")  # 0.015% of buy
    assert c.dp_charge == D("13.50")
    assert c.gst == D("3.00")  # 18% of (3.0888 + 0.104 + 13.5)
    assert c.slippage == D("104.00")  # 0.1% each side
    assert c.total == D("235.19")
    assert c.charges == D("131.19")  # total minus slippage


def test_zero_quantity_has_no_dp_charge() -> None:
    c = round_trip_costs(D(500), D(540), 0, CostModel())
    assert c.total == D("0.00")


def test_brokerage_per_order_counts_twice() -> None:
    c = round_trip_costs(D(500), D(540), 100, CostModel(brokerage_per_order=D(20)))
    assert c.brokerage == D("40.00")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"risk_pct": D("0.03")},
        {"neutral_risk_pct": D("0.02")},
        {"neutral_risk_pct": D(0)},
        {"max_stop_pct": D(1)},
        {"reward_r": D("0.5")},
        {"drawdown_halve_pct": D("0.2")},
        {"skip_above_atr": D("0.1")},
    ],
)
def test_bad_settings(kwargs: dict[str, D]) -> None:
    with pytest.raises(InvalidModelError):
        RiskSettings(**kwargs)  # type: ignore[arg-type]
