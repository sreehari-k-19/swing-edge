"""Walk-forward and stability for the momentum portfolio (ADR 0005)."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date

import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.momentum import MomentumConfig, run_momentum
from swing_edge.application.backtest.walk_forward import STABILITY_STEP, _windows
from swing_edge.domain.portfolio.momentum import DEFAULT_MOMENTUM, MomentumParams
from swing_edge.domain.portfolio.stats import portfolio_stats


@dataclass(frozen=True, slots=True)
class MomentumWindow:
    train: tuple[date, date]
    test_year: int
    chosen: str
    test_return: float


def momentum_variants(base: MomentumParams = DEFAULT_MOMENTUM) -> dict[str, MomentumParams]:
    """Base plus lookback, portfolio size and buffer moved by -/+20% (one at a time)."""
    lo, hi = 1 - STABILITY_STEP, 1 + STABILITY_STEP
    return {
        "base": base,
        "lookback -20%": replace(base, lookback=round(base.lookback * lo)),
        "lookback +20%": replace(base, lookback=round(base.lookback * hi)),
        "top_n -20%": replace(base, top_n=round(base.top_n * lo)),
        "top_n +20%": replace(base, top_n=round(base.top_n * hi)),
        "buffer -20%": replace(
            base, buffer_rank=max(round(base.top_n * hi), round(base.buffer_rank * lo))
        ),
        "buffer +20%": replace(base, buffer_rank=round(base.buffer_rank * hi)),
    }


def run_on(data: BacktestData, config: MomentumConfig, days: Sequence[date]) -> pd.Series:
    return run_momentum(replace(data, days=list(days)), config).equity


def momentum_walk_forward(
    data: BacktestData, config: MomentumConfig, variants: dict[str, MomentumParams]
) -> tuple[pd.Series, list[MomentumWindow]]:
    """Pick the best-Sharpe variant on 3 training years; chain the next-year results."""
    windows: list[MomentumWindow] = []
    pieces: list[pd.Series] = []
    level = float(config.capital)
    for train, test in _windows(data.days):
        sharpe = {
            name: portfolio_stats(run_on(data, replace(config, params=p), train)).sharpe
            for name, p in variants.items()
        }
        chosen = max(sharpe, key=lambda k: (sharpe[k], k == "base"))
        test_equity = run_on(data, replace(config, params=variants[chosen]), test)
        scaled = test_equity / float(config.capital) * level
        level = float(scaled.iloc[-1])
        pieces.append(scaled)
        ret = float(test_equity.iloc[-1] / test_equity.iloc[0] - 1)
        windows.append(MomentumWindow((train[0], train[-1]), test[0].year, chosen, ret))
    oos = pd.concat(pieces) if pieces else pd.Series(dtype=float)
    return oos, windows


LONG_LOOKBACK = round(DEFAULT_MOMENTUM.lookback * (1 + STABILITY_STEP))  # 8 months


def drawdown_configs(base: MomentumConfig) -> dict[str, MomentumConfig]:
    """User decision 2026-12-12: brake, 8-month lookback, and both (plus the base)."""
    long_params = replace(base.params, lookback=LONG_LOOKBACK)
    return {
        "base": base,
        "brake": replace(base, enforce_brake=True),
        "lookback 8m": replace(base, params=long_params),
        "brake + 8m": replace(base, enforce_brake=True, params=long_params),
    }


def config_walk_forward(
    data: BacktestData, configs: dict[str, MomentumConfig]
) -> tuple[pd.Series, list[MomentumWindow]]:
    """Walk-forward over whole configurations: best training Sharpe, chained test years."""
    windows: list[MomentumWindow] = []
    pieces: list[pd.Series] = []
    level: float | None = None
    for train, test in _windows(data.days):
        sharpe = {
            name: portfolio_stats(run_on(data, c, train)).sharpe for name, c in configs.items()
        }
        chosen = max(sharpe, key=lambda k: (sharpe[k], k == "base"))
        cfg = configs[chosen]
        test_equity = run_on(data, cfg, test)
        start = float(cfg.capital) if level is None else level
        scaled = test_equity / float(cfg.capital) * start
        level = float(scaled.iloc[-1])
        pieces.append(scaled)
        ret = float(test_equity.iloc[-1] / test_equity.iloc[0] - 1)
        windows.append(MomentumWindow((train[0], train[-1]), test[0].year, chosen, ret))
    return (pd.concat(pieces) if pieces else pd.Series(dtype=float)), windows
