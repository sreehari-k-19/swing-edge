"""v3 order sizing with the spec risk limits (ADR 0011: limits kept). Pure, Decimal.

Size on the reference price (signal close): risk per share = `stop_pct` x price. The fill
re-derives stop and target from the actual fill price (`exit_levels`); quantity stays.
"""

from dataclasses import dataclass
from decimal import Decimal

from swing_edge.domain.chance.exits import ExitRule, exit_levels
from swing_edge.domain.market.models import Regime
from swing_edge.domain.risk.costs import CostModel, round_trip_costs
from swing_edge.domain.risk.portfolio import (
    PortfolioState,
    RejectReason,
    candidate_reasons,
    risk_budget,
)
from swing_edge.domain.risk.settings import RiskSettings
from swing_edge.domain.risk.sizing import position_size


@dataclass(frozen=True, slots=True)
class ChancePlan:
    symbol: str
    quantity: int  # 0 when rejected
    planned_risk: Decimal
    rejected: tuple[RejectReason, ...] = ()


def plan_chance(
    symbol: str,
    sector: str | None,
    ref_price: Decimal,
    *,
    state: PortfolioState,
    regime: Regime,
    settings: RiskSettings,
    rule: ExitRule,
    costs: CostModel,
) -> ChancePlan:
    """Quantity for one v3 candidate after every spec risk rule (spec: risk engine)."""
    levels = exit_levels(ref_price, rule)
    budget = risk_budget(state, regime, settings)
    qty = position_size(ref_price, levels.stop, budget, state.capital, settings)
    planned_risk = (ref_price - levels.stop) * qty
    reasons = candidate_reasons(
        symbol, sector, planned_risk, state=state, regime=regime, s=settings
    )
    if qty < 1:
        reasons.append(RejectReason.ZERO_QUANTITY)
    else:
        trip = round_trip_costs(ref_price, levels.target, qty, costs)
        value = ref_price * qty
        if (
            trip.charges > settings.max_cost_pct_of_value * value
            or trip.charges > settings.max_cost_share_of_risk * planned_risk
        ):
            reasons.append(RejectReason.COSTS_TOO_HIGH)
    if reasons:
        return ChancePlan(symbol, 0, Decimal(0), tuple(dict.fromkeys(reasons)))
    return ChancePlan(symbol, qty, planned_risk)
