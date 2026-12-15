"""v1 vs v2.1 (docs/v2.1-test-plan.md): steps, robustness grid, benchmarks, go/no-go.

Every number here was fixed in the plan before the first run. Research only.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.momentum import MomentumConfig, run_momentum
from swing_edge.domain.journal.stats import max_drawdown
from swing_edge.domain.portfolio.momentum import (
    DEFAULT_MOMENTUM,
    MomentumParams,
    month_ends,
    risk_adjusted_scores,
)
from swing_edge.domain.portfolio.total_return import excess_sharpe, without_years, yearly_rate
from swing_edge.domain.risk.costs import CostModel

RISK_FREE = 0.065  # plan
REPORT_FROM = date(2019, 1, 1)  # plan
DROPPED_YEARS = frozenset({2021, 2023})  # plan
SHARPE_SLACK = 0.05  # plan go/no-go 1
CAPITAL = Decimal(1_000_000)
SMALL_CAPITAL = Decimal(100_000)
SLIPPAGES = (Decimal("0.001"), Decimal("0.0015"))
V21_PARAMS = MomentumParams(top_n=12, buffer_rank=20)
SECTOR_LIMIT = 3
GRID_MONTHS = {5: 105, 6: 126, 9: 189, 12: 252}
GRID_STOCKS = (8, 10, 12, 15, 20)
GRID_EXITS = (15, 20, 25, 30)
EW_SIZE = 200


@dataclass(frozen=True, slots=True)
class StudyInputs:
    data: BacktestData
    sectors: Mapping[str, str]
    dividends: Mapping[date, Mapping[str, float]]
    vix_guard: frozenset[date]


@dataclass(frozen=True, slots=True)
class Numbers:
    cagr: float
    sharpe: float
    max_drawdown: float
    cagr_without: float  # 2021 and 2023 removed
    sharpe_without: float


def numbers(equity: pd.Series, start: date = REPORT_FROM) -> Numbers:
    """From `start` on."""
    cut = equity[[d >= start for d in equity.index]]
    rest = without_years(cut, DROPPED_YEARS)
    return Numbers(
        yearly_rate(cut),
        excess_sharpe(cut, RISK_FREE),
        max_drawdown(cut),
        yearly_rate(rest),
        excess_sharpe(rest, RISK_FREE),
    )


def v1_config(inputs: StudyInputs, capital: Decimal = CAPITAL) -> MomentumConfig:
    return MomentumConfig(capital=capital, params=DEFAULT_MOMENTUM, dividends=inputs.dividends)


def v21_steps(inputs: StudyInputs, base: MomentumConfig) -> dict[str, MomentumConfig]:
    """v1, then each v2.1 change added on top of the ones before (plan order)."""
    one = replace(base, params=V21_PARAMS)
    two = replace(one, sectors=inputs.sectors, max_per_sector=SECTOR_LIMIT)
    three = replace(two, scores=adjusted_scores(inputs.data, two.params))
    four = replace(three, extra_weak=inputs.vix_guard)
    return {
        "v1": base,
        "+ 12 stocks, exit 20": one,
        "+ 3 per sector": two,
        "+ rank by return / volatility": three,
        "+ VIX jump guard (= v2.1)": four,
    }


def adjusted_scores(data: BacktestData, params: MomentumParams) -> pd.DataFrame:
    closes = pd.DataFrame({s: f["close"] for s, f in data.bars.items()}).sort_index()
    return risk_adjusted_scores(closes, params)


def run(data: BacktestData, config: MomentumConfig) -> pd.Series:
    return run_momentum(data, config).equity


def with_slippage(config: MomentumConfig, rate: Decimal) -> MomentumConfig:
    return replace(config, costs=CostModel(slippage_rate=rate))


def grid(inputs: StudyInputs) -> list[tuple[int, int, int, Numbers]]:
    """v2.1 rules over lookback (months), stock count and exit rank."""
    full = v21_steps(inputs, v1_config(inputs))["+ VIX jump guard (= v2.1)"]
    out = []
    for months, lookback in GRID_MONTHS.items():
        scores = adjusted_scores(inputs.data, replace(V21_PARAMS, lookback=lookback))
        for stocks in GRID_STOCKS:
            for exit_rank in (e for e in GRID_EXITS if e >= stocks):
                params = MomentumParams(lookback=lookback, top_n=stocks, buffer_rank=exit_rank)
                config = replace(full, params=params, scores=scores)
                out.append((months, stocks, exit_rank, numbers(run(inputs.data, config))))
    return out


def equal_weight_top(data: BacktestData, size: int = EW_SIZE) -> pd.Series:
    """Substitute benchmark: equal weight in the `size` most traded universe stocks.

    Re-picked at each month-end, dividends not included here (added by the caller), no costs.
    """
    closes = pd.DataFrame({s: f["close"] for s, f in data.bars.items()}).sort_index()
    turnover = pd.DataFrame({s: f["close"] * f["volume"] for s, f in data.bars.items()})
    average = turnover.sort_index().rolling(20, min_periods=1).mean()
    members = pd.DataFrame(False, index=closes.index, columns=closes.columns)
    picked: list[str] = []
    ends = set(month_ends(data.days))
    for day in closes.index:
        members.loc[day, picked] = True  # chosen at an earlier close
        if day in ends:
            names = list(data.universe.get(day, frozenset()) & set(closes.columns))
            picked = [str(s) for s in average.loc[day, names].nlargest(size).index]
    returns = closes.ffill().pct_change(fill_method=None).where(members)
    return (1 + returns.mean(axis=1).reindex(list(data.days)).fillna(0.0)).cumprod()


def go_no_go(
    v1: Numbers, v21: Numbers, benchmarks: Mapping[str, tuple[Numbers, Numbers]]
) -> list[tuple[str, bool]]:
    """The plan's three rules; every one must pass.

    `benchmarks`: name -> (v2.1, benchmark) over the same dates.
    """
    out = [
        (
            f"Sharpe {v21.sharpe:.2f} >= v1 {v1.sharpe:.2f} - {SHARPE_SLACK}",
            v21.sharpe >= v1.sharpe - SHARPE_SLACK,
        ),
        (
            f"max drawdown {v21.max_drawdown:.1%} no worse than v1 {v1.max_drawdown:.1%}",
            v21.max_drawdown <= v1.max_drawdown,
        ),
    ]
    for name, (mine, b) in benchmarks.items():
        out.append(
            (
                f"without 2021+2023 beats {name}: return {mine.cagr_without:.1%} vs "
                f"{b.cagr_without:.1%}, Sharpe {mine.sharpe_without:.2f} vs {b.sharpe_without:.2f}",
                mine.cagr_without > b.cagr_without and mine.sharpe_without > b.sharpe_without,
            )
        )
    return out
