"""Backup daily index bars from yfinance, for days missing from NSE's archive."""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pandas as pd

from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, IndexBar

YAHOO_TICKERS = {NIFTY_50: "^NSEI", INDIA_VIX: "^INDIAVIX"}

type Downloader = Callable[..., Any]


def _yf_download(*args: Any, **kwargs: Any) -> Any:
    # Any: yfinance is untyped.
    import yfinance as yf  # noqa: PLC0415 - heavy import, only needed when fetching

    return yf.download(*args, **kwargs)


class YFinanceIndexSource:
    """`IndexBackupSource` for the indices in `YAHOO_TICKERS`."""

    def __init__(self, download: Downloader = _yf_download) -> None:
        self._download = download

    def bars_between(self, index_name: str, start: date, end: date) -> list[IndexBar]:
        ticker = YAHOO_TICKERS.get(index_name)
        if ticker is None:
            raise DataSourceError(f"no backup ticker for {index_name}")
        try:
            frame = self._download(
                ticker,
                start=start,
                end=end + timedelta(days=1),
                auto_adjust=False,
                progress=False,
                threads=False,
            )
        # yfinance raises many unrelated exception types (HTTP, JSON, rate limit).
        except Exception as exc:
            raise DataSourceError(f"yfinance download failed for {ticker}: {exc}") from exc
        return _bars_from(frame, index_name, ticker)


def _bars_from(frame: Any, index_name: str, ticker: str) -> list[IndexBar]:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return []
    if isinstance(frame.columns, pd.MultiIndex):
        frame = frame.xs(ticker, axis=1, level=-1)
    bars = []
    for ts, row in frame.iterrows():
        try:
            bars.append(
                IndexBar(
                    index_name,
                    pd.Timestamp(ts).date(),
                    float(row["Open"]),
                    float(row["High"]),
                    float(row["Low"]),
                    float(row["Close"]),
                )
            )
        except (InvalidModelError, KeyError, TypeError, ValueError):
            continue
    return bars
