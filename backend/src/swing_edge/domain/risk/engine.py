"""Risk engine: turn a signal into a trade card, or explain why not (spec: risk engine).

Risk rules override every signal: a high-scoring trade that breaks a rule is dropped.
"""

from dataclasses import dataclass, field

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import Regime
from swing_edge.domain.risk.costs import CostBreakdown, CostModel, round_trip_costs
from swing_edge.domain.risk.models import TradeCard
from swing_edge.domain.risk.money import to_decimal
from swing_edge.domain.risk.portfolio import (
    PortfolioState,
    RejectReason,
    candidate_reasons,
    risk_budget,
)
from swing_edge.domain.risk.settings import RiskSettings
from swing_edge.domain.risk.sizing import compute_stop, compute_target, entry_zone, position_size
from swing_edge.domain.signals.models import Signal


@dataclass(frozen=True, slots=True)
class PlanInput:
    """Everything the engine needs beyond the signal itself."""

    signal: Signal
    atr: float
    swing_low: float
    sector: str | None
    expected_hold_days: tuple[int, int]
    reason: str = ""
    risks: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PlanResult:
    card: TradeCard | None
    rejected: tuple[RejectReason, ...] = ()
    costs: CostBreakdown | None = None
    notes: tuple[str, ...] = field(default=())

    @property
    def accepted(self) -> bool:
        return self.card is not None


def plan_trade(
    plan: PlanInput,
    state: PortfolioState,
    regime: Regime,
    settings: RiskSettings,
    costs: CostModel,
) -> PlanResult:
    """Levels, size and costs for one candidate, with every applicable risk rule checked."""
    budget = risk_budget(state, regime, settings)
    try:
        close, atr = to_decimal(plan.signal.close), to_decimal(plan.atr)
        low, high, skip = entry_zone(close, atr, settings)
        stop = compute_stop(high, to_decimal(plan.swing_low), atr, settings)
        target = compute_target(high, stop, settings)
    except InvalidModelError as exc:
        return PlanResult(None, (RejectReason.INVALID_LEVELS,), notes=(str(exc),))

    qty = position_size(high, stop, budget, state.capital, settings)
    planned_risk = (high - stop) * qty
    reasons = candidate_reasons(
        plan.signal.symbol, plan.sector, planned_risk, state=state, regime=regime, s=settings
    )
    if qty < 1:
        reasons.append(RejectReason.ZERO_QUANTITY)
        return PlanResult(None, tuple(dict.fromkeys(reasons)))

    trip = round_trip_costs(high, target, qty, costs)
    value = high * qty
    if (
        trip.charges > settings.max_cost_pct_of_value * value
        or trip.charges > settings.max_cost_share_of_risk * planned_risk
    ):
        reasons.append(RejectReason.COSTS_TOO_HIGH)
    if reasons:
        return PlanResult(None, tuple(dict.fromkeys(reasons)), trip)

    card = TradeCard(
        symbol=plan.signal.symbol,
        setup=plan.signal.setup,
        as_of=plan.signal.as_of,
        score=plan.signal.score,
        entry_low=low,
        entry_high=high,
        skip_above=skip,
        stop_loss=stop,
        target=target,
        quantity=qty,
        expected_hold_days=plan.expected_hold_days,
        reason=plan.reason,
        risks=plan.risks,
    )
    return PlanResult(card, (), trip)
