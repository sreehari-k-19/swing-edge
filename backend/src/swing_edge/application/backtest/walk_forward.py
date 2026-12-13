"""Walk-forward test and parameter stability (spec: backtesting and validation, items 2 and 5).

Walk-forward: for each window, pick the variant with the best expectancy on the training
years, then trade it on the next year. Only the combined test-year trades count.
Stability: move one setting at a time by +/-20% and run the whole period.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date

import pandas as pd

from swing_edge.application.backtest.engine import (
    BacktestConfig,
    BacktestData,
    BacktestResult,
    ClosedTrade,
    run_backtest,
)
from swing_edge.application.backtest.prepare import compute_triggers
from swing_edge.domain.journal.stats import PerformanceStats, r_stats
from swing_edge.domain.signals.breakout import BreakoutParams
from swing_edge.domain.signals.rs_leader import RSParams
from swing_edge.domain.signals.setups import SetupParams, setup_of
from swing_edge.domain.signals.trend_pullback import DEFAULT_PARAMS, PullbackParams

TRAIN_YEARS = 3  # spec: tune on 3 years
TEST_YEARS = 1  # spec: test on the next 1 year, then roll forward
MIN_TRAIN_TRADES = 30  # a variant needs enough training trades to be picked
STABILITY_STEP = 0.20  # spec: results must hold when settings move by +/-20%


@dataclass(frozen=True, slots=True)
class Variant:
    name: str
    params: SetupParams


@dataclass(frozen=True, slots=True)
class WindowResult:
    train: tuple[date, date]
    test: tuple[date, date]
    chosen: str
    train_stats: PerformanceStats
    test_stats: PerformanceStats


@dataclass(frozen=True, slots=True)
class WalkForwardResult:
    windows: tuple[WindowResult, ...]
    test_trades: tuple[ClosedTrade, ...]
    variants_tried: int

    def stats(self) -> PerformanceStats:
        return r_stats([float(t.trade.r_multiple or 0) for t in self.test_trades])


def stability_variants(base: SetupParams = DEFAULT_PARAMS) -> list[Variant]:
    """The base, plus each setting moved down and up by 20% (one at a time)."""
    if isinstance(base, BreakoutParams):
        return _breakout_variants(base)
    if isinstance(base, RSParams):
        return _rs_variants(base)
    return _pullback_variants(base)


def _rs_variants(base: RSParams) -> list[Variant]:
    lo, hi = 1 - STABILITY_STEP, 1 + STABILITY_STEP
    return [
        Variant("base", base),
        Variant("top_pct -20%", replace(base, top_pct=base.top_pct * lo)),
        Variant("top_pct +20%", replace(base, top_pct=base.top_pct * hi)),
        Variant("range_atr -20%", replace(base, range_atr_mult=base.range_atr_mult * lo)),
        Variant("range_atr +20%", replace(base, range_atr_mult=base.range_atr_mult * hi)),
    ]


def _breakout_variants(base: BreakoutParams) -> list[Variant]:
    lo, hi = 1 - STABILITY_STEP, 1 + STABILITY_STEP
    return [
        Variant("base", base),
        Variant("lookback -20%", replace(base, lookback=max(2, round(base.lookback * lo)))),
        Variant("lookback +20%", replace(base, lookback=round(base.lookback * hi))),
        Variant("volume_mult -20%", replace(base, volume_mult=base.volume_mult * lo)),
        Variant("volume_mult +20%", replace(base, volume_mult=base.volume_mult * hi)),
        Variant("range_atr -20%", replace(base, range_atr_mult=base.range_atr_mult * lo)),
        Variant("range_atr +20%", replace(base, range_atr_mult=base.range_atr_mult * hi)),
    ]


def _pullback_variants(base: PullbackParams) -> list[Variant]:
    lo, hi = 1 - STABILITY_STEP, 1 + STABILITY_STEP
    days_down = max(1, round(base.pullback_days * lo))
    days_up = max(days_down + 1, round(base.pullback_days * hi))
    candidates: list[tuple[str, PullbackParams]] = [
        ("base", base),
        ("pullback_days -20%", replace(base, pullback_days=days_down)),
        ("pullback_days +20%", replace(base, pullback_days=days_up)),
        ("touch_tolerance -20%", replace(base, touch_tolerance=base.touch_tolerance * lo)),
        ("touch_tolerance +20%", replace(base, touch_tolerance=base.touch_tolerance * hi)),
        ("rsi_low -20%", replace(base, rsi_low=base.rsi_low * lo)),
        ("rsi_low +20%", replace(base, rsi_low=base.rsi_low * hi)),
        ("rsi_high -20%", replace(base, rsi_high=base.rsi_high * lo)),
        ("rsi_high +20%", replace(base, rsi_high=base.rsi_high * hi)),
    ]
    return [Variant(name, p) for name, p in candidates if p.rsi_low < p.rsi_high]


def run_variant(
    data: BacktestData, variant: Variant, config: BacktestConfig, days: Sequence[date]
) -> BacktestResult:
    """Backtest one variant over a subset of days (bars and filters are reused)."""
    if not days:
        return BacktestResult((), pd.Series(dtype=float), {})
    triggers = compute_triggers(
        data.bars,
        days[0],
        days[-1],
        variant.params,
        universe=data.universe,
        nifty_ret=data.nifty_ret_63,
    )
    sub = replace(data, days=list(days), triggers=triggers, setup=setup_of(variant.params))
    return run_backtest(sub, config)


def stability(
    data: BacktestData, config: BacktestConfig, variants: Sequence[Variant]
) -> dict[str, PerformanceStats]:
    """Full-period stats per variant."""
    return {v.name: run_variant(data, v, config, data.days).stats() for v in variants}


def walk_forward(
    data: BacktestData, config: BacktestConfig, variants: Sequence[Variant]
) -> WalkForwardResult:
    windows: list[WindowResult] = []
    test_trades: list[ClosedTrade] = []
    for train_days, test_days in _windows(data.days):
        scored = {v.name: (v, run_variant(data, v, config, train_days).stats()) for v in variants}
        eligible = {k: vs for k, vs in scored.items() if vs[1].trades >= MIN_TRAIN_TRADES} or scored
        name = max(eligible, key=lambda k: (eligible[k][1].expectancy_r, k == "base"))
        chosen, train_stats = scored[name]
        test = run_variant(data, chosen, config, test_days)
        test_trades += test.trades
        windows.append(
            WindowResult(
                (train_days[0], train_days[-1]),
                (test_days[0], test_days[-1]),
                name,
                train_stats,
                test.stats(),
            )
        )
    return WalkForwardResult(tuple(windows), tuple(test_trades), len(variants))


def _windows(days: Sequence[date]) -> list[tuple[list[date], list[date]]]:
    """Calendar-year windows: train on TRAIN_YEARS, test on the next TEST_YEARS, roll by one."""
    by_year: Mapping[int, list[date]] = _group_years(days)
    years = sorted(by_year)
    out = []
    for i in range(TRAIN_YEARS, len(years) - TEST_YEARS + 1):
        train = [d for y in years[i - TRAIN_YEARS : i] for d in by_year[y]]
        test = [d for y in years[i : i + TEST_YEARS] for d in by_year[y]]
        out.append((train, test))
    return out


def _group_years(days: Sequence[date]) -> dict[int, list[date]]:
    grouped: dict[int, list[date]] = {}
    for d in days:
        grouped.setdefault(d.year, []).append(d)
    return grouped
