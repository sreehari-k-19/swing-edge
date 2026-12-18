"""AI swing lane routes (ADR 0014). One write action: "Ask AI now". No orders, ever."""

from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from sqlalchemy.orm import Session, sessionmaker

from swing_edge.application.use_cases.ai_picks import PickStores
from swing_edge.application.use_cases.ai_plans import PlanScorecard
from swing_edge.application.use_cases.ai_swing import ask_swing, swing_scorecard
from swing_edge.core.clock import SystemClock, to_ist
from swing_edge.core.config import Settings
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.ai.illustration import EXAMPLE_CAPITAL, example_pnl, example_position
from swing_edge.domain.ai.plan import AiPlan
from swing_edge.domain.ai.plan_sim import hold_until
from swing_edge.domain.live.rules import market_hours
from swing_edge.domain.portfolio.momentum import DEFAULT_MOMENTUM
from swing_edge.domain.risk.costs import CostModel
from swing_edge.entrypoints.api.schemas import (
    AiPlanOut,
    PlanLineOut,
    PlanScorecardOut,
    PlanTradeOut,
)
from swing_edge.entrypoints.jobs.analysts import build_planners
from swing_edge.entrypoints.upstox_wiring import live_price_source
from swing_edge.infrastructure.persistence.repositories import SqlSwingPlanRepository

ASK_HEADER = "ai-swing"
NIFTY_200 = "NIFTY 200"


def plan_out(plan: AiPlan) -> AiPlanOut:
    """API shape of one AI plan."""
    return AiPlanOut(
        as_of=plan.as_of,
        regime=plan.regime,
        model=plan.model,
        cash=plan.cash,
        lines=[
            PlanLineOut(
                symbol=x.symbol,
                entry=x.entry.value,
                weight=x.weight,
                stop_pct=x.stop_pct,
                hold_weeks=x.hold_weeks,
                why=x.why,
            )
            for x in plan.lines
        ],
    )


def scorecard_out(card: PlanScorecard) -> PlanScorecardOut:
    """API shape of a plan scorecard (open trades have reason "open")."""
    return PlanScorecardOut(
        trades=[
            PlanTradeOut(
                symbol=t.symbol,
                weight=t.weight,
                entry_day=t.entry_day,
                exit_day=t.exit_day,
                reason=t.reason.value,
                ret=t.ret,
                entry_price=f"{t.entry_price:.2f}",
                exit_price=f"{t.exit_price:.2f}",
                stop_price=None if t.stop_price is None else f"{t.stop_price:.2f}",
                hold_weeks=t.hold_weeks,
                example_shares=example_position(t.weight, t.entry_price)[0],
                example_amount=str(example_position(t.weight, t.entry_price)[1]),
                example_pnl=str(example_pnl(t.weight, t.entry_price, t.exit_price)),
                hold_until=hold_until(t.entry_day, t.hold_weeks),
                target_price=None if t.target_price is None else f"{t.target_price:.2f}",
            )
            for t in card.trades
        ],
        total=card.total,
        benchmark_total=card.benchmark_total,
        stopped=card.stopped,
        target_hits=card.target_hits,
        example_capital=str(EXAMPLE_CAPITAL),
    )


def add_ai_swing_routes(
    app: FastAPI,
    sessions: sessionmaker[Session],
    stores: PickStores,
    repo: SqlSwingPlanRepository,
    settings: Settings,
) -> None:
    @app.get("/ai/swing", response_model=AiPlanOut)
    def swing_plan() -> AiPlanOut:
        """The latest AI swing plan (ADR 0014): untested; limits enforced by code."""
        saved = repo.all()
        if not saved:
            raise HTTPException(404, "no AI swing plan yet")
        return plan_out(saved[-1])

    @app.get("/ai/swing/scorecard", response_model=PlanScorecardOut)
    def swing_card() -> PlanScorecardOut:
        """Paper result of every swing plan vs Nifty 200, after costs."""
        return scorecard_out(swing_scorecard(stores, repo, CostModel(), NIFTY_200))

    @app.post("/ai/swing/ask", response_model=AiPlanOut)
    def swing_ask(x_swing_edge: Annotated[str | None, Header()] = None) -> AiPlanOut:
        """Ask the AI now, on the latest loaded day. The header stops other web pages."""
        if x_swing_edge != ASK_HEADER:
            raise HTTPException(403, "missing X-Swing-Edge header")
        planners = build_planners(settings)
        if not planners:
            raise HTTPException(503, "no AI model configured (SWING_LLM_ORDER)")
        try:
            with live_price_source(settings, sessions) as live:
                during = market_hours(to_ist(SystemClock().now()))
                plan = ask_swing(stores, repo, planners, DEFAULT_MOMENTUM, live if during else None)
        except DataSourceError as exc:
            raise HTTPException(409, str(exc)) from exc
        if plan is None:
            raise HTTPException(503, "no model answered, or no stock to choose from")
        return plan_out(plan)
