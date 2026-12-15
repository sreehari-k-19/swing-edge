"""Use case: ask the AI for a swing plan on any day (ADR 0014). Paper only, untested."""

from collections.abc import Sequence

from swing_edge.application.ports.models import PlanRepository, TradePlanner
from swing_edge.application.use_cases.ai_picks import PickStores
from swing_edge.application.use_cases.ai_plans import PlanScorecard, make_plan, plan_scorecard
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.ai.plan import AiPlan
from swing_edge.domain.portfolio.momentum import MomentumParams
from swing_edge.domain.risk.costs import CostModel


def ask_swing(
    stores: PickStores,
    plans: PlanRepository,
    planners: Sequence[TradePlanner],
    params: MomentumParams,
) -> AiPlan | None:
    """Plan for the latest loaded day. None when no model answers. Raises if no data."""
    day = stores.prices.latest_trade_date()
    if day is None:
        raise DataSourceError("no price data loaded yet")
    return make_plan(day, stores, plans, planners, params)


def swing_scorecard(
    stores: PickStores, plans: PlanRepository, costs: CostModel, benchmark: str
) -> PlanScorecard:
    """Paper result of every swing plan so far (same maths as the other lanes)."""
    return plan_scorecard(stores, plans, costs, benchmark, swing=True)
