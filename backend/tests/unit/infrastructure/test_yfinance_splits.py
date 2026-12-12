from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
import yfinance

from swing_edge.core.clock import FixedClock
from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.market_data import yfinance_splits
from swing_edge.infrastructure.market_data.yfinance_splits import YFinanceSplitSource


class CountingFetch:
    def __init__(self, data: dict[date, float]) -> None:
        self.data = data
        self.calls: list[str] = []

    def __call__(self, symbol: str) -> dict[date, float]:
        self.calls.append(symbol)
        return self.data


def make(
    tmp_path: Path, fetch: CountingFetch, sleeps: list[float]
) -> tuple[YFinanceSplitSource, FixedClock]:
    clock = FixedClock(datetime(2026, 12, 12, tzinfo=UTC))
    return YFinanceSplitSource(tmp_path, clock, fetch=fetch, sleep=sleeps.append), clock


def test_returns_actions_and_skips_ratio_one(tmp_path: Path) -> None:
    fetch = CountingFetch({date(2024, 10, 28): 2.0, date(2010, 1, 1): 1.0})
    source, _ = make(tmp_path, fetch, [])
    [action] = source.splits_for("RELIANCE")
    assert (action.ex_date, action.ratio, action.source) == (date(2024, 10, 28), 2.0, "yfinance")


def test_cache_used_until_stale(tmp_path: Path) -> None:
    fetch = CountingFetch({date(2024, 10, 28): 2.0})
    source, clock = make(tmp_path, fetch, [])
    source.splits_for("M&M")
    source.splits_for("M&M")
    assert fetch.calls == ["M&M"]
    clock.advance(timedelta(days=8))
    source.splits_for("M&M")
    assert fetch.calls == ["M&M", "M&M"]


def test_rate_limit_between_fetches(tmp_path: Path) -> None:
    sleeps: list[float] = []
    source, _ = make(tmp_path, CountingFetch({}), sleeps)
    source.splits_for("A")
    source.splits_for("B")
    assert sleeps == [1.0]


class FakeTicker:
    def __init__(self, symbol: str) -> None:
        if symbol == "BOOM.NS":
            raise RuntimeError("HTTP 429")
        self.splits = None if symbol == "GONE.NS" else _series()


def _series() -> object:
    idx = pd.DatetimeIndex([pd.Timestamp("2024-10-28 09:15", tz="Asia/Kolkata")])
    return pd.Series([2.0], index=idx)


def test_fetch_maps_yfinance_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(yfinance, "Ticker", FakeTicker)
    assert yfinance_splits.fetch_yfinance_splits("RELIANCE") == {date(2024, 10, 28): 2.0}
    assert yfinance_splits.fetch_yfinance_splits("GONE") == {}
    with pytest.raises(DataSourceError, match="429"):
        yfinance_splits.fetch_yfinance_splits("BOOM")
