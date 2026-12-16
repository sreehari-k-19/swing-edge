"""Use case: monthly AI full plan and its paper scorecard (ADR 0009 option C)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from swing_edge.application.ports.models import PlanRepository, TradePlanner
from swing_edge.application.use_cases.ai_picks import PickStores, pick_facts, round_trip_rate
from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.ai.news_check import prompt_hash
from swing_edge.domain.ai.picks import N_PICKS, PickFacts
from swing_edge.domain.ai.plan import AiPlan, build_plan_prompt
from swing_edge.domain.ai.plan_sim import ExitReason, PlanTrade, simulate_plans
from swing_edge.domain.portfolio.momentum import MomentumParams
from swing_edge.domain.portfolio.rebalance import buy_cost_rate
from swing_edge.domain.risk.costs import CostModel

log = get_logger(__name__)


def make_plan(
    day: date,
    stores: PickStores,
    plans: PlanRepository,
    planners: Sequence[TradePlanner],
    params: MomentumParams,
    *,
    n: int = N_PICKS,
    facts: list[PickFacts] | None = None,
) -> AiPlan | None:
    """Ask the planners in order; reuse today's saved plan when the facts are unchanged."""
    facts = facts if facts is not None else pick_facts(day, stores, params)
    if not facts:
        return None
    regime_value = regime_history(stores.indices, day - timedelta(days=14), day).by_day.get(day)
    regime = regime_value.value if regime_value is not None else None
    prompt = build_plan_prompt(day, regime, facts, n)
    key = prompt_hash(prompt)
    saved = plans.get(day)
    if saved is not None and saved.prompt_hash == key:
        return saved
    pool = [f.symbol for f in facts]
    for planner in planners:
        try:
            lines = planner.plan(prompt, pool, n)
        except DataSourceError as exc:
            log.warning("planner_failed", planner=planner.name, error=str(exc))
            continue
        result = AiPlan(day, regime, lines, planner.name, key)
        plans.save(result)
        return result
    return None


@dataclass(frozen=True, slots=True)
class PlanScorecard:
    trades: tuple[PlanTrade, ...]
    equity: pd.Series  # starting at 1
    benchmark: pd.Series  # Nifty 200, starting at 1 on the first fill

    @property
    def total(self) -> float | None:
        return float(self.equity.iloc[-1] - 1) if not self.equity.empty else None

    @property
    def benchmark_total(self) -> float | None:
        return float(self.benchmark.iloc[-1] - 1) if not self.benchmark.empty else None

    @property
    def stopped(self) -> int:
        return sum(t.reason is ExitReason.STOP for t in self.trades)

    @property
    def target_hits(self) -> int:
        return sum(t.reason is ExitReason.TARGET for t in self.trades)


def plan_scorecard(
    stores: PickStores,
    plans: PlanRepository,
    costs: CostModel,
    benchmark: str,
    *,
    swing: bool = False,
) -> PlanScorecard:
    saved = plans.all()
    last = stores.prices.latest_trade_date()
    empty = pd.Series(dtype=float)
    if not saved or last is None:
        return PlanScorecard((), empty, empty)
    first = saved[0].as_of
    days = sorted(stores.prices.trade_dates(first, last))
    symbols = {line.symbol for p in saved for line in p.buys}
    opens, closes = _panels(stores, symbols, first, last)
    buy = float(buy_cost_rate(costs))
    trades, equity = simulate_plans(
        saved,
        opens,
        closes,
        days,
        buy_rate=buy,
        sell_rate=round_trip_rate(costs) - buy,
        swing=swing,
    )
    bars = stores.indices.get_bars(benchmark, equity.index[0] if not equity.empty else first, last)
    index = pd.Series([b.close for b in bars], index=[b.trade_date for b in bars], dtype=float)
    return PlanScorecard(tuple(trades), equity, index / index.iloc[0] if not index.empty else index)


def _panels(
    stores: PickStores, symbols: set[str], start: date, end: date
) -> tuple[pd.DataFrame, pd.DataFrame]:
    opens, closes = {}, {}
    for s in sorted(symbols):
        candles = stores.prices.get_candles(s, start, end, adjusted=True)
        opens[s] = pd.Series({c.trade_date: c.open for c in candles}, dtype=float)
        closes[s] = pd.Series({c.trade_date: c.close for c in candles}, dtype=float)
    return pd.DataFrame(opens).sort_index(), pd.DataFrame(closes).sort_index()
