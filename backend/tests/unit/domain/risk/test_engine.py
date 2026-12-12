from datetime import date
from decimal import Decimal as D

from swing_edge.domain.market.models import Regime
from swing_edge.domain.risk.costs import CostModel
from swing_edge.domain.risk.engine import PlanInput, plan_trade
from swing_edge.domain.risk.portfolio import OpenPosition, PortfolioState, RejectReason
from swing_edge.domain.risk.settings import RiskSettings
from swing_edge.domain.signals.models import SetupType, Signal

S, COSTS = RiskSettings(), CostModel()
DAY = date(2026, 12, 11)


def plan(
    close: float = 502.33, atr: float = 16.0, swing: float = 490.0, sector: str | None = "IT"
) -> PlanInput:
    signal = Signal("ABC", DAY, SetupType.TREND_PULLBACK, Regime.BULLISH, close, 78.0)
    return PlanInput(
        signal, atr, swing, sector, (5, 10), reason="pullback", risks=("results in 12d",)
    )


def state(capital: int = 1_000_000, *positions: OpenPosition) -> PortfolioState:
    return PortfolioState(D(capital), D(capital), D(0), tuple(positions))


def test_accepted_card() -> None:
    result = plan_trade(plan(), state(), Regime.BULLISH, S, COSTS)
    card = result.card
    assert result.accepted and card is not None
    assert (card.entry_low, card.entry_high, card.skip_above) == (
        D("502.30"),
        D("506.35"),
        D("510.35"),
    )
    assert card.stop_loss == D("489.95")  # swing low 490 minus one tick
    assert card.target == D("539.15")  # 2R from the top of the zone
    # Risk allows 609 (10,000 / 16.40) but the 20% cap binds: 2,00,000 / 506.35 = 394
    assert card.quantity == 394
    assert card.risk_amount <= D(10_000)
    assert card.reward_to_risk >= D(2)
    assert card.reason == "pullback"
    assert result.costs is not None
    assert result.costs.total < S.max_cost_share_of_risk * card.risk_amount


def test_bearish_regime_rejects() -> None:
    result = plan_trade(plan(), state(), Regime.BEARISH, S, COSTS)
    assert not result.accepted
    assert RejectReason.BEARISH_REGIME in result.rejected
    assert RejectReason.ZERO_QUANTITY in result.rejected


def test_small_capital_fails_cost_filter() -> None:
    # Rs 10,000 account: Rs 100 risk -> 6 shares; the fixed DP charge alone is > 15% of risk
    result = plan_trade(plan(), state(10_000), Regime.BULLISH, S, COSTS)
    assert result.rejected == (RejectReason.COSTS_TOO_HIGH,)
    assert result.costs is not None


def test_tiny_capital_zero_quantity() -> None:
    result = plan_trade(plan(atr=200.0, swing=300.0), state(1_000), Regime.BULLISH, S, COSTS)
    assert result.rejected == (RejectReason.ZERO_QUANTITY,)


def test_invalid_levels() -> None:
    result = plan_trade(plan(atr=0.0), state(), Regime.BULLISH, S, COSTS)
    assert result.rejected == (RejectReason.INVALID_LEVELS,)
    assert result.notes


def test_portfolio_rules_reject_without_card() -> None:
    held = state(1_000_000, OpenPosition("ABC", "IT", D(0)))
    result = plan_trade(plan(), held, Regime.BULLISH, S, COSTS)
    assert result.rejected == (RejectReason.ALREADY_HOLDING,)
    assert result.card is None


def test_neutral_regime_halves_size() -> None:
    bull = plan_trade(plan(), state(), Regime.BULLISH, S, COSTS).card
    neutral = plan_trade(plan(), state(), Regime.NEUTRAL, S, COSTS).card
    assert bull is not None and neutral is not None
    assert neutral.quantity == 304  # 0.5% risk: 5,000 / 16.40
    assert neutral.risk_amount <= D(5000) < bull.risk_amount
