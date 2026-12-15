"""v3 walk-forward and Gate v3 (ADR 0011): the v2 windows, with v2 as the baseline.

For each test year: pick the spec variant with the best Sharpe on the 3 training years,
trade it on the test year from cash, chain the years. Momentum v2 runs on the same years.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date

import pandas as pd

from swing_edge.application.backtest.chance import (
    ChanceConfig,
    ChanceData,
    ChanceTrade,
    run_chance,
)
from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.momentum import MomentumConfig
from swing_edge.application.backtest.momentum_validation import run_on
from swing_edge.application.backtest.walk_forward import _windows
from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.chance.gate import edge_year_share, gate_v3
from swing_edge.domain.chance.spec import ChanceSpec
from swing_edge.domain.portfolio.stats import (
    GateCheck,
    mc_drawdown,
    monthly_returns,
    portfolio_stats,
)


@dataclass(frozen=True, slots=True)
class ChanceWindow:
    test_year: int
    chosen: str
    return_pct: float
    v2_return: float
    trades: int
    mean_r: float


@dataclass(frozen=True, slots=True)
class ChanceWalk:
    oos: pd.Series
    v2_oos: pd.Series
    windows: tuple[ChanceWindow, ...]
    trades: tuple[ChanceTrade, ...]  # closed trades of the test years
    variants_full: Mapping[str, pd.Series]


def chance_walk_forward(
    data: BacktestData,
    variants: Mapping[str, ChanceSpec],
    build: Callable[[ChanceSpec], ChanceData],
    config: ChanceConfig,
) -> ChanceWalk:
    """`build` turns a spec into backtest inputs; `config.rule` is taken from each spec."""
    prepared = {
        name: (build(v), replace(config, rule=v.exit_rule())) for name, v in variants.items()
    }
    v2 = MomentumConfig(capital=config.capital, costs=config.costs)
    levels = [float(config.capital)] * 2
    pieces: tuple[list[pd.Series], list[pd.Series]] = ([], [])
    windows: list[ChanceWindow] = []
    trades: list[ChanceTrade] = []
    for train, test in _windows(data.days):
        sharpe = {
            name: portfolio_stats(run_chance(replace(d, days=train), c).equity).sharpe
            for name, (d, c) in prepared.items()
        }
        chosen = max(sharpe, key=lambda k: (sharpe[k], k == "base"))
        chosen_data, chosen_config = prepared[chosen]
        result = run_chance(replace(chosen_data, days=test), chosen_config)
        v2_equity = run_on(data, v2, test)
        for i, equity in enumerate((result.equity, v2_equity)):
            scaled = equity / float(config.capital) * levels[i]
            levels[i] = float(scaled.iloc[-1])
            pieces[i].append(scaled)
        trades.extend(result.trades)
        windows.append(_window(test[0], chosen, result.equity, v2_equity, result.trades))
    full = {n: run_chance(d, c).equity for n, (d, c) in prepared.items()}
    return ChanceWalk(_chain(pieces[0]), _chain(pieces[1]), tuple(windows), tuple(trades), full)


def _window(
    first: date,
    chosen: str,
    equity: pd.Series,
    v2_equity: pd.Series,
    trades: tuple[ChanceTrade, ...],
) -> ChanceWindow:
    rs = [float(t.r_multiple) for t in trades]
    return ChanceWindow(
        first.year,
        chosen,
        _ret(equity),
        _ret(v2_equity),
        len(trades),
        sum(rs) / len(rs) if rs else 0.0,
    )


def _ret(equity: pd.Series) -> float:
    return float(equity.iloc[-1] / equity.iloc[0] - 1)


def _chain(pieces: list[pd.Series]) -> pd.Series:
    return pd.concat(pieces) if pieces else pd.Series(dtype=float)


def chance_checks(walk: ChanceWalk, benchmark: pd.Series) -> list[GateCheck]:
    """The Gate v3 table (benchmark = Nifty 200 daily closes)."""
    if walk.oos.empty:
        raise InvalidModelError("no out-of-sample test years: need at least 4 calendar years")
    bench = benchmark.loc[walk.oos.index[0] : walk.oos.index[-1]]
    r_by_year: dict[int, list[float]] = {w.test_year: [] for w in walk.windows}
    for t in walk.trades:
        r_by_year[t.exit_date.year].append(float(t.r_multiple))
    bench_cagr = portfolio_stats(benchmark.loc[: walk.oos.index[-1]]).cagr
    stable = all(portfolio_stats(e).cagr > bench_cagr for e in walk.variants_full.values())
    mc = (mc_drawdown(monthly_returns(walk.oos)), mc_drawdown(monthly_returns(bench)))
    return gate_v3(
        portfolio_stats(walk.oos),
        portfolio_stats(walk.v2_oos),
        mc,
        edge_share=edge_year_share(r_by_year),
        stable=stable,
    )
