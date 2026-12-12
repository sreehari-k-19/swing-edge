from decimal import Decimal as D

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import Regime
from swing_edge.domain.risk.portfolio import (
    OpenPosition,
    PortfolioState,
    RejectReason,
    blocking_reasons,
    candidate_reasons,
    risk_budget,
)
from swing_edge.domain.risk.settings import RiskSettings

S = RiskSettings()
CAP = D(100_000)
BULL, NEUTRAL, BEAR = Regime.BULLISH, Regime.NEUTRAL, Regime.BEARISH


def state(
    *positions: OpenPosition, capital: D = CAP, peak: D = CAP, week: D = D(0)
) -> PortfolioState:
    return PortfolioState(capital, peak, week, tuple(positions))


def pos(symbol: str, sector: str = "IT", risk: D = D(1000)) -> OpenPosition:
    return OpenPosition(symbol, sector, risk)


def test_budget_by_regime() -> None:
    assert risk_budget(state(), BULL, S) == D("1000.00")
    assert risk_budget(state(), NEUTRAL, S) == D("500.00")
    assert risk_budget(state(), BEAR, S) == D("0.00")


def test_drawdown_brake() -> None:
    assert risk_budget(state(capital=D(90_000), peak=CAP), BULL, S) == D("450.00")  # halved
    paused = state(capital=D(85_000), peak=CAP)
    assert risk_budget(paused, BULL, S) == D("0.00")
    assert RejectReason.DRAWDOWN_PAUSE in blocking_reasons(paused, BULL, S)


def test_weekly_loss_limit() -> None:
    hit = state(week=D(-3000))
    assert RejectReason.WEEKLY_LOSS_LIMIT in blocking_reasons(hit, BULL, S)
    assert risk_budget(state(week=D(-2999)), BULL, S) == D("1000.00")


def test_budget_limited_by_remaining_open_risk() -> None:
    four = state(pos("A", "S1"), pos("B", "S2"), pos("C", "S3"), pos("D", "S4", D("4500")))
    assert risk_budget(four, BULL, S) == D("0.00")  # 7.5k open > 5k cap
    some = state(pos("A", risk=D(4400)))
    assert risk_budget(some, BULL, S) == D("600.00")


def test_position_limits_by_regime() -> None:
    three = state(pos("A", "S1"), pos("B", "S2"), pos("C", "S3", D(0)))
    assert RejectReason.MAX_POSITIONS in blocking_reasons(three, NEUTRAL, S)
    assert blocking_reasons(three, BULL, S) == []
    five = state(*(pos(f"S{i}", f"X{i}", D(0)) for i in range(5)))
    assert RejectReason.MAX_POSITIONS in blocking_reasons(five, BULL, S)


def test_candidate_caps() -> None:
    held = state(pos("ABC", "IT", D(0)), pos("XYZ", "IT", D(0)))
    reasons = candidate_reasons("ABC", "IT", D(1000), state=held, regime=BULL, s=S)
    assert reasons == [RejectReason.ALREADY_HOLDING, RejectReason.SECTOR_CAP]
    assert candidate_reasons("NEW", None, D(1000), state=held, regime=BULL, s=S) == []
    big = candidate_reasons("NEW", "PHARMA", D(5001), state=state(), regime=BULL, s=S)
    assert big == [RejectReason.OPEN_RISK_CAP]


def test_state_validation_and_metrics() -> None:
    s = state(pos("A", risk=D(700)), pos("B", risk=D(300)), capital=D(95_000), peak=CAP)
    assert s.open_risk == D(1000)
    assert s.drawdown == D("0.05")
    with pytest.raises(InvalidModelError):
        PortfolioState(D(0), D(0), D(0))
    with pytest.raises(InvalidModelError):
        PortfolioState(D(100), D(50), D(0))
