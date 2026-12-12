"""Backup daily closes from yfinance (split-adjusted `Close`), for validation only."""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pandas as pd

from swing_edge.core.errors import DataSourceError

type Downloader = Callable[..., Any]


def _yf_download(*args: Any, **kwargs: Any) -> Any:
    # Any: yfinance is untyped.
    import yfinance as yf  # noqa: PLC0415 - heavy import, only needed when fetching

    return yf.download(*args, **kwargs)


class YFinanceCloseSource:
    """`BackupCloseSource` using one batch download per day."""

    def __init__(self, download: Downloader = _yf_download) -> None:
        self._download = download

    def closes_for(self, symbols: list[str], day: date) -> dict[str, float]:
        if not symbols:
            return {}
        tickers = [f"{s}.NS" for s in symbols]
        try:
            frame = self._download(
                tickers,
                start=day,
                end=day + timedelta(days=1),
                auto_adjust=False,
                progress=False,
                threads=False,
            )
        # yfinance raises many unrelated exception types (HTTP, JSON, rate limit).
        except Exception as exc:
            raise DataSourceError(f"yfinance download failed: {exc}") from exc
        return _closes_from(frame, symbols)


def _closes_from(frame: Any, symbols: list[str]) -> dict[str, float]:
    if not isinstance(frame, pd.DataFrame) or frame.empty or "Close" not in frame.columns:
        return {}
    close: Any = frame["Close"]  # Any: DataFrame, or Series for one ticker in old yfinance
    if isinstance(close, pd.Series):
        close = close.to_frame(name=f"{symbols[0]}.NS")
    last = close.iloc[-1]
    out = {}
    for symbol in symbols:
        value = last.get(f"{symbol}.NS")
        if value is not None and pd.notna(value):
            out[symbol] = float(value)
    return out
