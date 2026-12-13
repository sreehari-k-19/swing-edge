from datetime import date, timedelta

import numpy as np
import pandas as pd

from swing_edge.application.backtest.engine import BacktestConfig, run_backtest
from swing_edge.application.backtest.prepare import Stores, prepare_backtest_data
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, Candle, IndexBar
from swing_edge.domain.signals.models import SetupType
from swing_edge.domain.signals.rs_leader import RSParams
from tests.fakes import MemoryBans, MemoryEvents, MemoryIndices, MemoryPrices, MemoryUniverse

START = date(2023, 1, 2)
DAYS = [START + timedelta(days=i) for i in range(500)]


def stores() -> Stores:
    rng = np.random.default_rng(11)
    closes = 100 * np.exp(np.cumsum(rng.normal(0.001, 0.015, len(DAYS))))
    prices = MemoryPrices()
    prices.upsert_candles(
        Candle("ABC", d, c, c * 1.01, c * 0.99, c, 100_000)
        for d, c in zip(DAYS, closes, strict=True)
    )
    indices = MemoryIndices()
    indices.upsert_bars(
        [
            IndexBar(NIFTY_50, d, 10_000 + i, 10_000 + i, 10_000 + i, 10_000 + i)
            for i, d in enumerate(DAYS)
        ]
        + [IndexBar(INDIA_VIX, d, 14, 14, 14, 14) for d in DAYS]
    )
    universe = MemoryUniverse()
    range_days = DAYS[300:]
    universe.replace_range(
        range_days[0],
        range_days[-1],
        pd.DataFrame(
            {
                "trade_date": range_days,
                "symbol": ["ABC"] * len(range_days),
                "avg_turnover": [3e8] * len(range_days),
                "close": [100.0] * len(range_days),
            }
        ),
    )
    return Stores(prices, universe, indices, MemoryEvents(), MemoryBans({DAYS[310]: {"ABC"}}))


def test_prepare_and_run() -> None:
    start, end = DAYS[300], DAYS[-1]
    data = prepare_backtest_data(stores(), start, end)
    assert data.days[0] == start and data.days[-1] == end
    assert set(data.bars) == {"ABC"}
    assert data.bars["ABC"]["sma_200"].loc[start] > 0  # warm-up loaded before start
    assert all(start <= d <= end for d in data.triggers)
    assert data.bans[DAYS[310]] == frozenset({"ABC"})
    assert data.regime[end] is not None
    assert DAYS[-1] in data.nifty_ret_63
    result = run_backtest(data, BacktestConfig())
    assert len(result.equity) == len(data.days)
    by_year = result.stats_by(lambda t: str(t.trade.entry_date.year))
    assert sum(s.trades for s in by_year.values()) == len(result.trades)


def test_empty_universe() -> None:
    s = stores()
    empty = Stores(s.prices, MemoryUniverse(), s.indices, s.events, s.bans)
    data = prepare_backtest_data(empty, DAYS[300], DAYS[-1])
    assert data.bars == {} and data.triggers == {}


def test_rs_leader_triggers_from_stores() -> None:
    data = prepare_backtest_data(stores(), DAYS[300], DAYS[-1], RSParams(top_pct=1.0))
    assert data.setup is SetupType.RS_LEADER
    assert all(syms == ["ABC"] for syms in data.triggers.values())
