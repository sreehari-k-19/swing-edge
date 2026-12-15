from decimal import Decimal

from swing_edge.application.use_cases.ai_plans import make_plan
from swing_edge.application.use_cases.lane_compare import lane_compare
from swing_edge.domain.market.models import NIFTY_50
from swing_edge.domain.risk.costs import CostModel
from tests.unit.application.test_ai_picks import pick_stores
from tests.unit.application.test_ai_plans import Planner, Plans
from tests.unit.application.test_paper import DAYS, P, Paper


def test_no_data_anywhere_gives_three_empty_lanes() -> None:
    rows = lane_compare(pick_stores(), Plans(), Paper(cash=None), CostModel(), NIFTY_50)
    assert [r.name for r in rows] == ["Momentum v2 (paper)", "AI pick list", "AI full plan"]
    assert all(not r.has_data and r.too_early for r in rows)


def test_v2_paper_curve_and_ai_plan_show_up() -> None:
    st, plans, paper = pick_stores(), Plans(), Paper()
    for day in (DAYS[-90], DAYS[-60]):
        make_plan(day, st, plans, [Planner("ollama", True)], P)
    paper.equity = {DAYS[-30]: Decimal(100_000), DAYS[-1]: Decimal(110_000)}
    v2, picks, plan = lane_compare(st, plans, paper, CostModel(), NIFTY_50)
    assert v2.has_data and v2.total is not None and abs(v2.total - 0.10) < 1e-9
    assert v2.benchmark_total is not None  # same span, same index
    assert not picks.has_data
    assert plan.has_data and plan.total is not None and plan.total > 0
