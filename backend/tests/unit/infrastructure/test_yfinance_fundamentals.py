from datetime import date
from typing import Any

import pytest
import yfinance

from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.market_data import yfinance_fundamentals
from swing_edge.infrastructure.market_data.yfinance_fundamentals import (
    YFinanceFundamentalsSource,
    snapshot_from_info,
)

DAY = date(2026, 12, 12)
INFO = {
    "returnOnEquity": 0.08759,
    "debtToEquity": 44.325,
    "revenueGrowth": 0.298,
    "earningsGrowth": float("nan"),
    "sector": "Energy",
    "industry": " Oil & Gas Refining & Marketing ",
}


def test_units_converted() -> None:
    s = snapshot_from_info("RELIANCE", DAY, INFO)
    assert s is not None
    assert (s.roe_pct, s.debt_to_equity, s.sales_growth_pct) == (8.759, 0.4433, 29.8)
    assert s.profit_growth_pct is None  # NaN dropped
    assert s.promoter_pledge_pct is None
    assert (s.sector, s.industry) == ("Energy", "Oil & Gas Refining & Marketing")


@pytest.mark.parametrize("info", [{}, {"returnOnEquity": True, "sector": "  "}])
def test_nothing_useful_is_none(info: dict[str, Any]) -> None:
    assert snapshot_from_info("ABC", DAY, info) is None


def test_source_rate_limits() -> None:
    sleeps: list[float] = []
    source = YFinanceFundamentalsSource(lambda _s: INFO, sleep=sleeps.append)
    source.snapshot("A", DAY)
    source.snapshot("B", DAY)
    assert sleeps == [1.0]


class FakeTicker:
    def __init__(self, symbol: str) -> None:
        if symbol == "BOOM.NS":
            raise RuntimeError("429")
        self.info = INFO if symbol == "RELIANCE.NS" else None


def test_fetch_wraps_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(yfinance, "Ticker", FakeTicker)
    assert yfinance_fundamentals.fetch_yfinance_info("RELIANCE") == INFO
    assert yfinance_fundamentals.fetch_yfinance_info("NONE") == {}
    with pytest.raises(DataSourceError, match="429"):
        yfinance_fundamentals.fetch_yfinance_info("BOOM")
