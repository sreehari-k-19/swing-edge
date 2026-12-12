from datetime import date, timedelta

from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, IndexBar, Regime
from tests.fakes import MemoryIndices

START = date(2023, 1, 2)


def load(days: int = 300) -> MemoryIndices:
    indices = MemoryIndices()
    bars = []
    for i in range(days):
        day = START + timedelta(days=i)
        level = 10_000 + 10 * i
        bars.append(IndexBar(NIFTY_50, day, level, level, level, level))
        bars.append(IndexBar(INDIA_VIX, day, 14, 14, 14, 14))
    indices.upsert_bars(bars)
    return indices


def test_history_with_warm_up_from_before_start() -> None:
    indices = load()
    start = START + timedelta(days=250)
    history = regime_history(indices, start, START + timedelta(days=299))
    assert min(history.by_day) == start
    assert set(history.by_day.values()) == {Regime.BULLISH}
    assert history.counts() == {"bullish": 50}
    assert history.latest() == (START + timedelta(days=299), Regime.BULLISH)


def test_early_days_have_no_regime_and_empty_store() -> None:
    history = regime_history(load(), START, START + timedelta(days=10))
    assert history.counts() == {"none": 11}
    assert regime_history(MemoryIndices(), START, START).latest() is None
