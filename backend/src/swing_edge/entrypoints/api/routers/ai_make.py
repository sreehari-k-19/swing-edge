"""Buttons for the AI pick list and AI full plan (ADR 0008, ADR 0009 C). Same as the CLI --make."""

from typing import Annotated

from fastapi import FastAPI, Header, HTTPException

from swing_edge.application.ports.models import PlanRepository
from swing_edge.application.use_cases.ai_picks import PickStores, make_pick_list
from swing_edge.application.use_cases.ai_plans import make_plan
from swing_edge.core.config import Settings
from swing_edge.domain.ai.picks import AiPickList
from swing_edge.domain.portfolio.momentum import DEFAULT_MOMENTUM
from swing_edge.entrypoints.api.routers.ai_swing import plan_out
from swing_edge.entrypoints.api.schemas import (
    AiPickListOut,
    AiPickOut,
    AiPlanOut,
    PickAdviceOut,
)
from swing_edge.entrypoints.jobs.analysts import build_pickers, build_planners

MAKE_HEADER = "ai-make"


def pick_list_out(latest: AiPickList) -> AiPickListOut:
    """API shape of one AI pick list."""
    n = len(latest.picks)
    return AiPickListOut(
        as_of=latest.as_of,
        regime=latest.regime,
        model=latest.model,
        weight=1 / n if n else 0.0,
        picks=[
            AiPickOut(
                symbol=p.symbol,
                conviction=p.conviction,
                reasons_for=list(p.reasons_for),
                reasons_against=list(p.reasons_against),
                risks=list(p.risks),
                summary=p.summary,
                advice=(
                    PickAdviceOut(
                        timing=p.advice.timing.value,
                        timing_why=p.advice.timing_why,
                        size=p.advice.size.value,
                        size_why=p.advice.size_why,
                        stop_idea=p.advice.stop_idea,
                        hold_idea=p.advice.hold_idea,
                    )
                    if p.advice is not None
                    else None
                ),
            )
            for p in sorted(latest.picks, key=lambda p: -p.conviction)
        ],
    )


def add_ai_make_routes(
    app: FastAPI, stores: PickStores, plans: PlanRepository, settings: Settings
) -> None:
    @app.post("/ai/picks/make", response_model=AiPickListOut)
    def picks_make(x_swing_edge: Annotated[str | None, Header()] = None) -> AiPickListOut:
        """Ask the AI for the pick list now, on the latest loaded day (paper only)."""
        if x_swing_edge != MAKE_HEADER:
            raise HTTPException(403, "missing X-Swing-Edge header")
        day = stores.prices.latest_trade_date()
        pickers = build_pickers(settings)
        if day is None:
            raise HTTPException(409, "no price data loaded yet")
        if not pickers:
            raise HTTPException(503, "no AI model configured (SWING_LLM_ORDER)")
        result = make_pick_list(day, stores, pickers, DEFAULT_MOMENTUM)
        if result is None:
            raise HTTPException(503, "no model answered, or no stock to choose from")
        return pick_list_out(result)

    @app.post("/ai/plan/make", response_model=AiPlanOut)
    def plan_make(x_swing_edge: Annotated[str | None, Header()] = None) -> AiPlanOut:
        """Ask the AI for a full plan now, on the latest loaded day (paper only)."""
        if x_swing_edge != MAKE_HEADER:
            raise HTTPException(403, "missing X-Swing-Edge header")
        day = stores.prices.latest_trade_date()
        planners = build_planners(settings)
        if day is None:
            raise HTTPException(409, "no price data loaded yet")
        if not planners:
            raise HTTPException(503, "no AI model configured (SWING_LLM_ORDER)")
        result = make_plan(day, stores, plans, planners, DEFAULT_MOMENTUM)
        if result is None:
            raise HTTPException(503, "no model answered within the limits")
        return plan_out(result)
