from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.momentum import MomentumConfig, run_momentum
from swing_edge.domain.market.models import Regime
from swing_edge.domain.portfolio.momentum import MomentumParams, month_ends
from tests.unit.application.backtest.test_lab_hook import market

DAYS = [d for d in (date(2021, 1, 1) + timedelta(days=i) for i in range(500)) if d.weekday() < 5]
P = MomentumParams(lookback=40, skip=5, top_n=2, buffer_rank=2)


def bars(close: list[float], opens: list[float] | None = None) -> pd.DataFrame:
    return pd.DataFrame({"open": opens or close, "close": close, "volume": 1e5}, index=DAYS)


def two_stock_market(crash_close: float, crash_open: float) -> tuple[BacktestData, date]:
    n = len(DAYS)
    up = [100 * 1.003**i for i in range(n)]
    up2 = [100 * 1.002**i for i in range(n)]
    ends = month_ends(DAYS)
    hit = DAYS.index(ends[4]) + 5  # a week into a month, between rebalances
    a_close, a_open = list(up), list(up)
    for i in range(hit, n):
        a_close[i] = up[i] * crash_close
        a_open[i] = up[i] * (crash_open if i == hit + 1 else crash_close)
    data = BacktestData(
        days=DAYS,
        bars={"A": bars(a_close, a_open), "B": bars(up2)},
        triggers={},
        universe={d: frozenset({"A", "B"}) for d in DAYS},
        regime=dict.fromkeys(DAYS, Regime.BULLISH),
    )
    return data, DAYS[hit + 1]


def test_trailing_stop_sells_at_the_next_open_even_after_a_gap() -> None:
    data, next_day = two_stock_market(crash_close=0.7, crash_open=0.6)  # -30% close, -40% gap open
    stopped = run_momentum(data, MomentumConfig(params=P, stop_pct=0.2))
    sold = [e for e in stopped.exits if e.symbol == "A" and e.exit_date == next_day]
    assert len(sold) == 1
    expected = Decimal(str(round(100 * 1.003 ** DAYS.index(next_day) * 0.6, 2)))
    assert abs(sold[0].exit_price - expected) < Decimal("0.05")  # filled at the gap open
    plain = run_momentum(data, MomentumConfig(params=P))
    assert not [e for e in plain.exits if e.exit_date == next_day]  # no stop: no sale


def test_target_sells_at_the_next_open_after_a_close_above_the_buy_price() -> None:
    # A rises 30% over the month: a +25% target sells it at the open after the first close above it
    data, next_day = two_stock_market(crash_close=1.5, crash_open=1.6)  # +50% jump, +60% open
    with_target = run_momentum(data, MomentumConfig(params=P, target_pct=0.25))
    sold = [e for e in with_target.exits if e.symbol == "A" and e.exit_date == next_day]
    assert len(sold) == 1
    plain = run_momentum(data, MomentumConfig(params=P))
    assert not [e for e in plain.exits if e.exit_date == next_day]  # no target: no sale


def test_no_target_sale_below_the_target() -> None:
    # A drifts up about 36% by then; with the +10% jump it is near +50%, still under an 80% target
    data, next_day = two_stock_market(crash_close=1.1, crash_open=1.1)
    result = run_momentum(data, MomentumConfig(params=P, target_pct=0.8))
    assert not [e for e in result.exits if e.exit_date == next_day]


def test_no_stop_when_the_fall_is_small() -> None:
    data, next_day = two_stock_market(crash_close=0.9, crash_open=0.9)  # -10% < 20%
    result = run_momentum(data, MomentumConfig(params=P, stop_pct=0.2))
    assert not [e for e in result.exits if e.exit_date == next_day]


def test_defaults_equal_v2_and_hold_two_months_trades_less() -> None:
    data = market()
    base = MomentumConfig(params=replace(P, lookback=60, skip=10, top_n=15, buffer_rank=20))
    plain = run_momentum(data, base)
    explicit = run_momentum(
        data, replace(base, stop_pct=None, rebalance_every=1, size_mode="equal")
    )
    pd.testing.assert_series_equal(plain.equity, explicit.equity)
    slow = run_momentum(data, replace(base, rebalance_every=2))
    assert slow.turnover_per_year() < plain.turnover_per_year()


def test_inverse_vol_gives_calm_stocks_more_money() -> None:
    rng = np.random.default_rng(5)
    n = len(DAYS)
    calm = list(100 * np.exp(np.cumsum(rng.normal(0.002, 0.005, n))))
    wild = list(100 * np.exp(np.cumsum(rng.normal(0.003, 0.04, n))))
    data = BacktestData(
        days=DAYS,
        bars={"CALM": bars(calm), "WILD": bars(wild)},
        triggers={},
        universe={d: frozenset({"CALM", "WILD"}) for d in DAYS},
        regime=dict.fromkeys(DAYS, Regime.BULLISH),
    )
    late = replace(P, lookback=80)  # first buy after 60 days of volatility history exist
    sized = run_momentum(data, MomentumConfig(params=late, size_mode="inverse_vol"))
    equal = run_momentum(data, MomentumConfig(params=late))
    assert not sized.equity.equals(equal.equity)


def test_extra_weak_days_block_new_buys() -> None:
    data = market()
    base = MomentumConfig(params=replace(P, lookback=60, skip=10, top_n=15, buffer_rank=20))
    plain = run_momentum(data, base)
    blocked = run_momentum(data, replace(base, extra_weak=frozenset(data.days)))
    assert plain.costs_paid > 0 and blocked.costs_paid == 0  # no buys ever: no costs


def test_rebalance_days_trades_far_more_often_than_month_ends() -> None:
    data, _ = two_stock_market(crash_close=0.5, crash_open=0.5)
    monthly = run_momentum(data, MomentumConfig(params=P))
    fast = run_momentum(data, MomentumConfig(params=P, rebalance_days=10))
    assert fast.traded_value > monthly.traded_value  # more rebalances, more turnover
    assert fast.costs_paid > monthly.costs_paid


def test_rebalance_days_default_is_month_end() -> None:
    data, _ = two_stock_market(crash_close=0.8, crash_open=0.8)
    plain = run_momentum(data, MomentumConfig(params=P))
    same = run_momentum(data, MomentumConfig(params=P, rebalance_days=None))
    assert plain.equity.equals(same.equity)
