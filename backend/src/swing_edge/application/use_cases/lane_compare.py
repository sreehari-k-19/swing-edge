"""Use case: every paper lane in one comparable table (docs/phase-compare-and-steal.md, C1).

Read only. Joins the v2 paper account with the AI pick list and AI full plan scorecards;
adds no rule and changes no lane.
"""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal

import pandas as pd

from swing_edge.application.ports.models import PlanRepository, VetoRepository
from swing_edge.application.ports.repositories import PaperRepository
from swing_edge.application.use_cases.ai_picks import PickStores, pick_scorecard
from swing_edge.application.use_cases.ai_plans import plan_scorecard
from swing_edge.application.use_cases.ai_vetoes import veto_scorecard
from swing_edge.application.use_cases.paper_trades import paper_book
from swing_edge.domain.ai.lanes import LaneSummary, curve_with_start, summarize_lane
from swing_edge.domain.risk.costs import CostModel


def lane_compare(
    stores: PickStores,
    plans: PlanRepository,
    paper: PaperRepository,
    vetoes: VetoRepository,
    *,
    costs: CostModel,
    benchmark: str,
    swing: PlanRepository | None = None,
) -> tuple[LaneSummary, ...]:
    """One row per lane, same maths for each: v2 paper, AI picks, full plan, v2 + vetoes, swing."""
    rows = (
        _v2_lane(stores, paper, benchmark),
        _picks_lane(stores, costs, benchmark),
        _plan_lane(stores, plans, costs, benchmark),
        _veto_lane(stores, paper, vetoes, costs, benchmark),
    )
    if swing is None:
        return rows
    card = plan_scorecard(stores, swing, costs, benchmark, swing=True)
    returns = [t.ret for t in card.trades]
    return (*rows, summarize_lane("AI swing (any day)", card.equity, card.benchmark, returns))


def _v2_lane(stores: PickStores, paper: PaperRepository, benchmark: str) -> LaneSummary:
    curve = paper.equity_curve()
    equity = _normalised(curve)
    book = paper_book(paper, stores.prices)
    returns = [t.pnl_pct for t in book.closed] if book is not None else []
    bench = _benchmark(stores, benchmark, equity)
    return summarize_lane("Momentum v2 (paper)", equity, bench, returns)


def _picks_lane(stores: PickStores, costs: CostModel, benchmark: str) -> LaneSummary:
    card = pick_scorecard(stores, costs, benchmark)
    returns = [p.ret for p in card.periods if not p.is_open]
    equity = (
        curve_with_start(card.periods[0].fill_day, card.equity) if card.periods else card.equity
    )
    return summarize_lane("AI pick list", equity, card.benchmark, returns)


def _plan_lane(
    stores: PickStores, plans: PlanRepository, costs: CostModel, benchmark: str
) -> LaneSummary:
    card = plan_scorecard(stores, plans, costs, benchmark)
    return summarize_lane("AI full plan", card.equity, card.benchmark, [t.ret for t in card.trades])


def _veto_lane(
    stores: PickStores,
    paper: PaperRepository,
    vetoes: VetoRepository,
    costs: CostModel,
    benchmark: str,
) -> LaneSummary:
    score = veto_scorecard(paper.cards(), vetoes, stores, costs, benchmark)
    periods = score.vetoed.periods
    equity = score.vetoed.equity
    if periods:
        equity = curve_with_start(periods[0].fill_day, equity)
    returns = [p.ret for p in periods if not p.is_open]
    return summarize_lane("v2 minus AI vetoes", equity, score.benchmark, returns)


def _normalised(curve: Mapping[date, Decimal]) -> pd.Series:
    """Paper equity (rupees) as a float curve starting at 1; empty when no data."""
    if not curve:
        return pd.Series(dtype=float)
    series = pd.Series({d: float(v) for d, v in curve.items()}).sort_index()
    return series / series.iloc[0]


def _benchmark(stores: PickStores, symbol: str, equity: pd.Series) -> pd.Series:
    if equity.empty:
        return pd.Series(dtype=float)
    bars = stores.indices.get_bars(symbol, equity.index[0], equity.index[-1])
    index = pd.Series([b.close for b in bars], index=[b.trade_date for b in bars], dtype=float)
    return index / index.iloc[0] if not index.empty else index
