from collections.abc import Sequence
from datetime import date

from swing_edge.application.use_cases.ai_plans import make_plan, plan_scorecard
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.ai.plan import AiPlan, Entry, PlanLine
from swing_edge.domain.market.models import NIFTY_50
from swing_edge.domain.risk.costs import CostModel
from tests.unit.application.test_ai_picks import pick_stores
from tests.unit.application.test_paper import DAYS, P


class Plans:
    def __init__(self) -> None:
        self.rows: dict[date, AiPlan] = {}

    def save(self, plan: AiPlan) -> None:
        self.rows[plan.as_of] = plan

    def get(self, as_of: date) -> AiPlan | None:
        return self.rows.get(as_of)

    def all(self) -> list[AiPlan]:
        return [self.rows[d] for d in sorted(self.rows)]


class Planner:
    def __init__(self, name: str, ok: bool) -> None:
        self.name, self.ok, self.calls = name, ok, 0

    def plan(self, prompt: str, pool: Sequence[str], n: int) -> tuple[PlanLine, ...]:
        self.calls += 1
        if not self.ok:
            raise DataSourceError("down")
        assert "5% to 30%" in prompt and "UP" in pool
        return (PlanLine("UP", Entry.NEXT_OPEN, 0.3, 0.15, 2, "trend"),)


def test_make_plan_fallback_and_reuse() -> None:
    st, plans = pick_stores(), Plans()
    down, ok = Planner("gemini", False), Planner("ollama", True)
    first = make_plan(DAYS[-1], st, plans, [down, ok], P)
    assert first is not None and first.model == "ollama" and first.buys[0].weight == 0.3
    assert make_plan(DAYS[-1], st, plans, [down, ok], P) == first and ok.calls == 1
    assert make_plan(DAYS[-1], pick_stores(), Plans(), [Planner("g", False)], P) is None


def test_scorecard_on_saved_plans() -> None:
    st, plans = pick_stores(), Plans()
    for day in (DAYS[-90], DAYS[-86]):  # a week apart: the second plan finds A held
        make_plan(day, st, plans, [Planner("ollama", True)], P)
    card = plan_scorecard(st, plans, CostModel(), NIFTY_50)
    assert [t.symbol for t in card.trades] == ["UP"]  # held 2 weeks, not bought twice
    assert card.total is not None and card.total > 0  # UP rises steadily
    assert card.stopped == 0 and card.benchmark_total is not None
    empty = plan_scorecard(pick_stores(), Plans(), CostModel(), NIFTY_50)
    assert empty.trades == () and empty.total is None
