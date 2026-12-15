"""v3 order planning (ADR 0011): spec risk limits, stop by % from the reference price."""

from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from swing_edge.domain.chance.exits import ExitRule
from swing_edge.domain.chance.plan import plan_chance
from swing_edge.domain.market.models import Regime
from swing_edge.domain.risk.costs import CostModel
from swing_edge.domain.risk.portfolio import OpenPosition, PortfolioState, RejectReason
from swing_edge.domain.risk.settings import RiskSettings

D = Decimal
RULE = ExitRule(stop_pct=D("0.10"), goal_r=D("2"), max_days=20)
S = RiskSettings()
COSTS = CostModel()


def _state(capital: str = "1000000", positions: tuple[OpenPosition, ...] = ()) -> PortfolioState:
    return PortfolioState(D(capital), D(capital), D(0), positions)


def test_size_is_one_percent_risk() -> None:
    plan = plan_chance(
        "A",
        "IT",
        D("100"),
        state=_state(),
        regime=Regime.BULLISH,
        settings=S,
        rule=RULE,
        costs=COSTS,
    )
    assert plan.quantity == 1000  # Rs 10,000 risk / Rs 10 per share
    assert plan.rejected == ()


def test_neutral_regime_half_risk() -> None:
    plan = plan_chance(
        "A",
        None,
        D("100"),
        state=_state(),
        regime=Regime.NEUTRAL,
        settings=S,
        rule=RULE,
        costs=COSTS,
    )
    assert plan.quantity == 500


def test_bearish_blocks() -> None:
    plan = plan_chance(
        "A",
        None,
        D("100"),
        state=_state(),
        regime=Regime.BEARISH,
        settings=S,
        rule=RULE,
        costs=COSTS,
    )
    assert plan.quantity == 0
    assert RejectReason.BEARISH_REGIME in plan.rejected


def test_sector_cap_and_holding() -> None:
    held = (OpenPosition("B", "IT", D(500)), OpenPosition("C", "IT", D(500)))
    plan = plan_chance(
        "A",
        "IT",
        D("100"),
        state=_state(positions=held),
        regime=Regime.BULLISH,
        settings=S,
        rule=RULE,
        costs=COSTS,
    )
    assert RejectReason.SECTOR_CAP in plan.rejected
    again = plan_chance(
        "B",
        "x",
        D("100"),
        state=_state(positions=held),
        regime=Regime.BULLISH,
        settings=S,
        rule=RULE,
        costs=COSTS,
    )
    assert RejectReason.ALREADY_HOLDING in again.rejected


def test_open_risk_cap() -> None:
    held = tuple(OpenPosition(s, None, D(10000)) for s in "BCD")  # 3% open
    plan = plan_chance(
        "A",
        None,
        D("100"),
        state=_state(positions=held),
        regime=Regime.BULLISH,
        settings=S,
        rule=RULE,
        costs=COSTS,
    )
    assert plan.quantity == 1000  # 1% more still fits under 5%
    full = (*held, OpenPosition("E", None, D(15000)))  # 4.5% open: only 0.5% left
    plan = plan_chance(
        "A",
        None,
        D("100"),
        state=_state(positions=full),
        regime=Regime.BULLISH,
        settings=S,
        rule=RULE,
        costs=COSTS,
    )
    assert plan.quantity == 500


def test_small_account_blocked_by_spec_cost_filter() -> None:
    """Rs 1 lakh: a ~Rs 10,000 buy pays fixed fees over 0.3% of value (spec filter)."""
    plan = plan_chance(
        "A",
        None,
        D("100"),
        state=_state("100000"),
        regime=Regime.BULLISH,
        settings=S,
        rule=RULE,
        costs=COSTS,
    )
    assert plan.rejected == (RejectReason.COSTS_TOO_HIGH,)


@given(
    price=st.decimals(D("20"), D("20000"), places=2),
    capital=st.decimals(D("100000"), D("5000000"), places=0),
    pct=st.decimals(D("0.08"), D("0.15"), places=2),
)
def test_never_over_one_percent_or_twenty_percent(
    price: Decimal, capital: Decimal, pct: Decimal
) -> None:
    rule = ExitRule(stop_pct=pct, goal_r=D("2"), max_days=20)
    plan = plan_chance(
        "A",
        None,
        price,
        state=_state(str(capital)),
        regime=Regime.BULLISH,
        settings=S,
        rule=rule,
        costs=COSTS,
    )
    assert plan.planned_risk <= capital * S.risk_pct
    assert plan.quantity * price <= capital * S.max_position_pct
