"""Lab walk-forward and stability (ADR 0007): the v2 windows, with v2 as the baseline.

For each test year: pick the spec variant with the best Sharpe on the 3 training years,
run it on the test year, chain the years. Plain momentum v2 runs on the same test years.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.momentum import MomentumConfig
from swing_edge.application.backtest.momentum_validation import run_on
from swing_edge.application.backtest.walk_forward import STABILITY_STEP, _windows
from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.lab.gate import deflated_sharpe, lab_gate
from swing_edge.domain.lab.score import LabInputs, composite_scores, guard_days
from swing_edge.domain.lab.spec import (
    MAX_BUFFER_RANK,
    MAX_REBALANCE_DAYS,
    MAX_STOP_PCT,
    MAX_TARGET_PCT,
    MAX_TOP_N,
    MIN_REBALANCE_DAYS,
    MIN_STOP_PCT,
    MIN_TARGET_PCT,
    MIN_TOP_N,
    StrategySpec,
    WeightedBlock,
    spec_hash,
)
from swing_edge.domain.portfolio.momentum import DEFAULT_MOMENTUM, MomentumParams
from swing_edge.domain.portfolio.stats import (
    GateCheck,
    mc_drawdown,
    monthly_returns,
    portfolio_stats,
)


@dataclass(frozen=True, slots=True)
class LabWindow:
    test_year: int
    chosen: str
    spec_return: float
    v2_return: float


@dataclass(frozen=True, slots=True)
class LabResult:
    oos: pd.Series  # chained out-of-sample equity of the spec
    v2_oos: pd.Series  # plain momentum v2 on the same test years
    windows: tuple[LabWindow, ...]
    variants_full: dict[str, pd.Series]  # each variant over the whole period (stability)


def spec_params(spec: StrategySpec, base: MomentumParams = DEFAULT_MOMENTUM) -> MomentumParams:
    return replace(base, top_n=spec.top_n, buffer_rank=spec.buffer_rank)


def spec_variants(spec: StrategySpec) -> dict[str, StrategySpec]:
    """Base plus each setting moved -/+20% one at a time (clamped to the limits)."""
    out: dict[str, StrategySpec] = {"base": spec}
    seen = {spec_hash(spec)}
    for name, variant in _candidates(spec):
        try:
            key = spec_hash(variant)
        except InvalidModelError:
            continue
        if key not in seen:
            seen.add(key)
            out[name] = variant
    return out


def _candidates(spec: StrategySpec) -> list[tuple[str, StrategySpec]]:
    found: list[tuple[str, StrategySpec]] = []
    for sign, label in ((-1, "-20%"), (1, "+20%")):
        factor = 1 + sign * STABILITY_STEP
        top_n = min(MAX_TOP_N, max(MIN_TOP_N, round(spec.top_n * factor)))
        found.append(
            _try(f"top_n {label}", spec, top_n=top_n, buffer_rank=max(spec.buffer_rank, top_n))
        )
        buffer = min(MAX_BUFFER_RANK, max(spec.top_n, round(spec.buffer_rank * factor)))
        found.append(_try(f"buffer {label}", spec, buffer_rank=buffer))
        if spec.stop_pct is not None:
            stop = min(MAX_STOP_PCT, max(MIN_STOP_PCT, spec.stop_pct * factor))
            found.append(_try(f"stop {label}", spec, stop_pct=round(stop, 4)))
        if spec.target_pct is not None:
            target = min(MAX_TARGET_PCT, max(MIN_TARGET_PCT, spec.target_pct * factor))
            found.append(_try(f"target {label}", spec, target_pct=round(target, 4)))
        if spec.rebalance_days is not None:
            days = min(
                MAX_REBALANCE_DAYS, max(MIN_REBALANCE_DAYS, round(spec.rebalance_days * factor))
            )
            found.append(_try(f"rebalance days {label}", spec, rebalance_days=days))
        for i, b in enumerate(spec.blocks):
            blocks = _scaled(spec.blocks, i, factor)
            found.append(_try(f"weight {b.block.value} {label}", spec, blocks=blocks))
        for g, (group, blocks_g) in enumerate(spec.group_weights):
            for i, b in enumerate(blocks_g):
                groups = list(spec.group_weights)
                groups[g] = (group, _scaled(blocks_g, i, factor))
                found.append(
                    _try(
                        f"{group}: weight {b.block.value} {label}",
                        spec,
                        group_weights=tuple(groups),
                    )
                )
    return [f for f in found if f[1] is not spec]


def _scaled(blocks: tuple[WeightedBlock, ...], i: int, factor: float) -> tuple[WeightedBlock, ...]:
    weight = max(-1.0, min(1.0, blocks[i].weight * factor))
    return (*blocks[:i], WeightedBlock(blocks[i].block, weight), *blocks[i + 1 :])


def _try(name: str, spec: StrategySpec, **changes: object) -> tuple[str, StrategySpec]:
    try:
        return name, replace(spec, **changes)  # type: ignore[arg-type]
    except InvalidModelError:
        return name, spec  # outside the limits: dropped by the caller


def lab_walk_forward(
    data: BacktestData,
    inputs: LabInputs,
    spec: StrategySpec,
    config: MomentumConfig | None = None,
    variants: Mapping[str, StrategySpec] | None = None,
) -> LabResult:
    base = config or MomentumConfig()
    chosen_from = dict(variants) if variants is not None else spec_variants(spec)
    configs = {
        name: replace(
            base,
            params=spec_params(v, base.params),
            scores=composite_scores(v, inputs, spec_params(v, base.params)),
            stop_pct=v.stop_pct,
            target_pct=v.target_pct,
            rebalance_every=v.hold_months,
            rebalance_days=v.rebalance_days,
            size_mode=v.size_mode.value,
            extra_weak=guard_days(v.market_guard, inputs),
        )
        for name, v in chosen_from.items()
    }
    spec_pieces: list[pd.Series] = []
    v2_pieces: list[pd.Series] = []
    windows: list[LabWindow] = []
    levels = [float(base.capital)] * 2
    for train, test in _windows(data.days):
        sharpe = {n: portfolio_stats(run_on(data, c, train)).sharpe for n, c in configs.items()}
        chosen = max(sharpe, key=lambda k: (sharpe[k], k == "base"))
        spec_eq, v2_eq = run_on(data, configs[chosen], test), run_on(data, base, test)
        for i, (eq, pieces) in enumerate(((spec_eq, spec_pieces), (v2_eq, v2_pieces))):
            scaled = eq / float(base.capital) * levels[i]
            levels[i] = float(scaled.iloc[-1])
            pieces.append(scaled)
        windows.append(LabWindow(test[0].year, chosen, _ret(spec_eq), _ret(v2_eq)))
    full = {n: run_on(data, c, data.days) for n, c in configs.items()}
    return LabResult(_chain(spec_pieces), _chain(v2_pieces), tuple(windows), full)


def _ret(equity: pd.Series) -> float:
    return float(equity.iloc[-1] / equity.iloc[0] - 1)


def _chain(pieces: list[pd.Series]) -> pd.Series:
    return pd.concat(pieces) if pieces else pd.Series(dtype=float)


def lab_checks(result: LabResult, benchmark: pd.Series, n_trials: int) -> list[GateCheck]:
    """The lab gate table for a walk-forward result (benchmark = Nifty 200 daily closes)."""
    if result.oos.empty:
        raise InvalidModelError("no out-of-sample test years: need at least 4 calendar years")
    start, end = result.oos.index[0], result.oos.index[-1]
    bench_oos = benchmark.loc[start:end]
    monthly = monthly_returns(result.oos)
    sharpe, skew, kurt = _moments(monthly)
    dsr = deflated_sharpe(sharpe, max(1, n_trials), max(2, len(monthly)), skew, kurt)
    bench_cagr = portfolio_stats(benchmark.loc[: result.oos.index[-1]]).cagr
    stable = all(portfolio_stats(eq).cagr > bench_cagr for eq in result.variants_full.values())
    mc = (mc_drawdown(monthly), mc_drawdown(monthly_returns(bench_oos)))
    return lab_gate(
        portfolio_stats(result.oos),
        portfolio_stats(result.v2_oos),
        portfolio_stats(bench_oos),
        mc,
        dsr=dsr,
        stable=stable,
    )


def _moments(values: list[float]) -> tuple[float, float, float]:
    """Per-period Sharpe, skewness and (plain, not excess) kurtosis; normal values if too few."""
    n = len(values)
    if n < 2:  # noqa: PLR2004
        return 0.0, 0.0, 3.0
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / n
    if var <= 0:
        return 0.0, 0.0, 3.0
    sd = var**0.5
    skew = sum((v - mean) ** 3 for v in values) / n / sd**3
    kurt = sum((v - mean) ** 4 for v in values) / n / var**2
    return mean / sd, skew, kurt
