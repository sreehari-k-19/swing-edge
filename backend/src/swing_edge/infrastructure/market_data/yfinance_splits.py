"""Splits and bonuses from yfinance (`SYMBOL.NS`), cached per symbol as JSON (ADR 0003)."""

import json
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

from swing_edge.core.clock import Clock
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.adjustment import ActionKind, CorporateAction

CACHE_MAX_AGE = timedelta(days=7)
SOURCE = "yfinance"

type SplitFetcher = Callable[[str], dict[date, float]]


def fetch_yfinance_splits(symbol: str) -> dict[date, float]:
    """Raw split ratios by ex-date from Yahoo. Empty for unknown or delisted symbols."""
    import yfinance as yf  # noqa: PLC0415 - heavy import, only needed when fetching

    try:
        series = yf.Ticker(f"{symbol}.NS").splits
    # yfinance raises many unrelated exception types (HTTP, JSON, rate limit).
    except Exception as exc:
        raise DataSourceError(f"yfinance failed for {symbol}: {exc}") from exc
    if series is None or len(series) == 0:
        return {}
    return {ts.date(): float(ratio) for ts, ratio in series.items()}


class YFinanceSplitSource:
    """`SplitSource` with a JSON cache and a rate limit."""

    def __init__(
        self,
        cache_dir: Path,
        clock: Clock,
        *,
        fetch: SplitFetcher = fetch_yfinance_splits,
        min_interval_s: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._cache_dir = cache_dir
        self._clock = clock
        self._fetch = fetch
        self._min_interval_s = min_interval_s
        self._sleep = sleep
        self._fetched_any = False

    def splits_for(self, symbol: str) -> list[CorporateAction]:
        ratios = self._cached(symbol)
        if ratios is None:
            if self._fetched_any:
                self._sleep(self._min_interval_s)
            self._fetched_any = True
            ratios = self._fetch(symbol)
            self._store(symbol, ratios)
        return [
            CorporateAction(symbol, day, ActionKind.SPLIT, ratio, SOURCE)
            for day, ratio in sorted(ratios.items())
            if ratio > 0 and ratio != 1
        ]

    def _path(self, symbol: str) -> Path:
        # '&' and '-' are legal NSE ticker characters and safe in file names.
        return self._cache_dir / f"{symbol}.json"

    def _cached(self, symbol: str) -> dict[date, float] | None:
        path = self._path(symbol)
        if not path.exists():
            return None
        payload = json.loads(path.read_text())
        if self._clock.now() - datetime.fromisoformat(payload["fetched_at"]) > CACHE_MAX_AGE:
            return None
        return {date.fromisoformat(d): float(r) for d, r in payload["splits"].items()}

    def _store(self, symbol: str, ratios: dict[date, float]) -> None:
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "fetched_at": self._clock.now().isoformat(),
            "splits": {d.isoformat(): r for d, r in sorted(ratios.items())},
        }
        self._path(symbol).write_text(json.dumps(payload, indent=1))
