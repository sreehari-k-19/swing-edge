"""Use case: ask the AI for a swing plan on any day (ADR 0014). Paper only, untested."""

from collections.abc import Sequence
from dataclasses import replace

from swing_edge.application.ports.market_data import LivePriceSource
from swing_edge.application.ports.models import PlanRepository, TradePlanner
from swing_edge.application.use_cases.ai_picks import PickStores, pick_facts
from swing_edge.application.use_cases.ai_plans import PlanScorecard, make_plan, plan_scorecard
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.ai.picks import PickFacts
from swing_edge.domain.ai.plan import AiPlan
from swing_edge.domain.portfolio.momentum import MomentumParams
from swing_edge.domain.risk.costs import CostModel

log = get_logger(__name__)


def ask_swing(
    stores: PickStores,
    plans: PlanRepository,
    planners: Sequence[TradePlanner],
    params: MomentumParams,
    live: LivePriceSource | None = None,
) -> AiPlan | None:
    """Plan for the latest loaded day. None when no model answers. Raises if no data.

    With a live price source the AI also sees each stock's move today against the last close
    (facts only: it still sets no price, quantity or order). A dead source is logged, not fatal.
    """
    day = stores.prices.latest_trade_date()
    if day is None:
        raise DataSourceError("no price data loaded yet")
    facts = pick_facts(day, stores, params)
    if live is not None and facts:
        facts = _with_live_moves(facts, live, stores.prices.closes_on(day))
    return make_plan(day, stores, plans, planners, params, facts=facts)


def _with_live_moves(
    facts: list[PickFacts], live: LivePriceSource, closes: dict[str, float]
) -> list[PickFacts]:
    try:
        prices = live.last_prices([f.symbol for f in facts])
    except DataSourceError as exc:
        log.warning("swing_live_prices_failed", error=str(exc))
        return facts
    out = []
    for f in facts:
        price, close = prices.get(f.symbol), closes.get(f.symbol)
        move = float(price) / close - 1 if price is not None and close else None
        out.append(replace(f, live_move=move))
    return out


def swing_scorecard(
    stores: PickStores, plans: PlanRepository, costs: CostModel, benchmark: str
) -> PlanScorecard:
    """Paper result of every swing plan so far (same maths as the other lanes)."""
    return plan_scorecard(stores, plans, costs, benchmark, swing=True)
