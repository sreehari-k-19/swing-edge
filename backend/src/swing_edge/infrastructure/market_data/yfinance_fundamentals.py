"""Fundamentals snapshot from yfinance `Ticker.info`.

Units from Yahoo: returnOnEquity and growth are fractions; debtToEquity is in percent
(44.3 means 0.443). Promoter pledge is not available from Yahoo.
"""

import math
import time
from collections.abc import Callable
from datetime import date
from typing import Any

from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot

SOURCE = "yfinance"
_PERCENT = 100.0

type InfoFetcher = Callable[[str], dict[str, Any]]


def fetch_yfinance_info(symbol: str) -> dict[str, Any]:
    import yfinance as yf  # noqa: PLC0415 - heavy import, only needed when fetching

    try:
        info = yf.Ticker(f"{symbol}.NS").info
    # yfinance raises many unrelated exception types (HTTP, JSON, rate limit).
    except Exception as exc:
        raise DataSourceError(f"yfinance info failed for {symbol}: {exc}") from exc
    return info if isinstance(info, dict) else {}


def snapshot_from_info(
    symbol: str, as_of: date, info: dict[str, Any]
) -> FundamentalsSnapshot | None:
    """None if Yahoo has nothing useful for the symbol."""
    snap = FundamentalsSnapshot(
        symbol=symbol,
        as_of=as_of,
        source=SOURCE,
        roe_pct=_scaled(info.get("returnOnEquity"), _PERCENT),
        debt_to_equity=_scaled(info.get("debtToEquity"), 1 / _PERCENT),
        sales_growth_pct=_scaled(info.get("revenueGrowth"), _PERCENT),
        profit_growth_pct=_scaled(info.get("earningsGrowth"), _PERCENT),
        sector=_text(info.get("sector")),
        industry=_text(info.get("industry")),
    )
    values = (snap.roe_pct, snap.debt_to_equity, snap.sales_growth_pct, snap.profit_growth_pct)
    return snap if any(v is not None for v in values) or snap.sector else None


class YFinanceFundamentalsSource:
    """`FundamentalsSource` with a simple rate limit."""

    def __init__(
        self,
        fetch: InfoFetcher = fetch_yfinance_info,
        *,
        min_interval_s: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._fetch = fetch
        self._min_interval_s = min_interval_s
        self._sleep = sleep
        self._fetched_any = False

    def snapshot(self, symbol: str, as_of: date) -> FundamentalsSnapshot | None:
        if self._fetched_any:
            self._sleep(self._min_interval_s)
        self._fetched_any = True
        return snapshot_from_info(symbol, as_of, self._fetch(symbol))


def _scaled(value: object, factor: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return round(float(value) * factor, 4)


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None
