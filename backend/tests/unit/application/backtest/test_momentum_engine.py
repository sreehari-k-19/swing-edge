from datetime import date, timedelta
from decimal import Decimal

import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.momentum import MomentumConfig, run_momentum
from swing_edge.application.backtest.momentum_validation import (
    config_walk_forward,
    drawdown_configs,
    momentum_variants,
    momentum_walk_forward,
)
from swing_edge.domain.market.models import Regime
from swing_edge.domain.portfolio.momentum import MomentumParams, month_ends
from swing_edge.domain.risk.costs import CostModel, side_costs

DAYS = [date(2019, 1, 1) + timedelta(days=i) for i in range(4 * 365)]
P = MomentumParams(lookback=40, skip=5, top_n=2, buffer_rank=3)


def bars(growth: float) -> pd.DataFrame:
    close = [100.0 * (1 + growth) ** i for i in range(len(DAYS))]
    return pd.DataFrame({"open": close, "close": close}, index=DAYS)


def data(regime: Regime = Regime.BULLISH) -> BacktestData:
    syms = {"UP": 0.002, "MID": 0.001, "FLAT": 0.0, "DOWN": -0.001}
    return BacktestData(
        days=DAYS,
        bars={s: bars(g) for s, g in syms.items()},
        triggers={},
        universe={d: frozenset(syms) for d in DAYS},
        regime=dict.fromkeys(DAYS, regime),
    )


def test_holds_the_strongest_and_grows() -> None:
    result = run_momentum(data(), MomentumConfig(params=P))
    assert result.equity.iloc[-1] > 1_000_000
    assert result.costs_paid > 0
    assert 0 < result.turnover_per_year() < 2  # buffer keeps the same leaders


def test_weak_market_buys_nothing() -> None:
    result = run_momentum(data(Regime.BEARISH), MomentumConfig(params=P))
    assert result.equity.iloc[-1] == 1_000_000 and result.costs_paid == 0


def test_side_costs() -> None:
    m = CostModel()
    buy, sell = (
        side_costs(Decimal(500), 100, m, buy=True),
        side_costs(Decimal(540), 100, m, buy=False),
    )
    assert buy == Decimal("109.31") and sell > Decimal("124")


def test_walk_forward_and_variants() -> None:
    variants = momentum_variants(P)
    assert len(variants) == 7 and variants["top_n +20%"].top_n == 2
    oos, windows = momentum_walk_forward(data(), MomentumConfig(params=P), {"base": P})
    assert [w.test_year for w in windows] == [2022]
    assert not oos.empty


def crash_data(recover_regime: Regime) -> BacktestData:
    """UP rises, then falls 30% over a month, then rises again."""
    base = data()
    up = base.bars["UP"].copy()
    n = len(DAYS)
    path = [100.0 * 1.002**i for i in range(n)]
    for i in range(400, 430):
        path[i] = path[399] * (1 - 0.01 * (i - 399))
    for i in range(430, n):
        path[i] = path[429] * 1.002 ** (i - 429)
    up["open"] = up["close"] = path
    regimes = {
        d: (Regime.BEARISH if 400 <= i < 500 else recover_regime) for i, d in enumerate(DAYS)
    }
    return BacktestData(DAYS, {**base.bars, "UP": up}, {}, base.universe, regimes)


def test_brake_cuts_then_returns() -> None:
    p1 = MomentumParams(lookback=40, skip=5, top_n=1, buffer_rank=1)
    braked = run_momentum(crash_data(Regime.BULLISH), MomentumConfig(params=p1, enforce_brake=True))
    free = run_momentum(crash_data(Regime.BULLISH), MomentumConfig(params=p1))
    assert len(braked.exits) > len(free.exits)  # brake sold during the crash
    assert braked.equity.iloc[-1] > 1_000_000  # and it got back in later


def test_drawdown_configs_and_walk_forward() -> None:
    configs = drawdown_configs(MomentumConfig(params=P))
    assert list(configs) == ["base", "brake", "lookback 8m", "brake + 8m"]
    assert configs["brake + 8m"].enforce_brake and configs["lookback 8m"].params.lookback == 151
    oos, windows = config_walk_forward(data(), {"base": MomentumConfig(params=P)})
    assert [w.test_year for w in windows] == [2022] and not oos.empty


def test_rerank_order_replaces_momentum_order() -> None:
    ends = month_ends(DAYS)
    plain = run_momentum(data(), MomentumConfig(params=P))
    flipped = {t: ["DOWN", "FLAT"] for t in ends}  # the model prefers the weakest two
    reranked = run_momentum(data(), MomentumConfig(params=P, rerank=flipped))
    assert reranked.equity.iloc[-1] < 1_000_000 < plain.equity.iloc[-1]
    same = {t: ["UP", "MID"] for t in ends}  # same as momentum: same result
    again = run_momentum(data(), MomentumConfig(params=P, rerank=same))
    assert again.equity.iloc[-1] == plain.equity.iloc[-1]
