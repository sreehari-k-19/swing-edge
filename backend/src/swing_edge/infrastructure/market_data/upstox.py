"""Upstox read-only market data (ADR 0010): live prices and a backup daily close.

Uses the Analytics Token: GET APIs only, so it cannot place, change or cancel orders.
Instruments are keyed `NSE_EQ|<ISIN>`; the ticker -> ISIN map comes from our symbols table.
"""

import json
from collections.abc import Iterator, Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any
from urllib.parse import quote

import httpx

from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.infrastructure.market_data.http import ArchiveClient, FileFetcher

BASE_URL = "https://api.upstox.com/v3"
MAX_KEYS_PER_CALL = 500  # Upstox: LTP V3 takes up to 500 instrument keys
MIN_INTERVAL_S = 0.25  # well under Upstox's 50 requests/second
CLOSE_IDX = 4  # candle array: [ts, open, high, low, close, volume, oi]

log = get_logger(__name__)


def upstox_client(token: str, transport: httpx.BaseTransport | None = None) -> ArchiveClient:
    """Rate-limited client that sends the Analytics Token as a Bearer header."""
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    return ArchiveClient(min_interval_s=MIN_INTERVAL_S, headers=headers, transport=transport)


def instrument_key(isin: str) -> str:
    return f"NSE_EQ|{isin}"


class _Instruments:
    """Ticker <-> Upstox instrument key, from the ticker -> ISIN map."""

    def __init__(self, isins: Mapping[str, str | None]) -> None:
        self._keys = {s: instrument_key(i) for s, i in isins.items() if i}

    def keys_for(self, symbols: Sequence[str]) -> dict[str, str]:
        known = {s: self._keys[s] for s in symbols if s in self._keys}
        unknown = sorted(set(symbols) - set(known))
        if unknown:
            log.warning("upstox_no_isin", symbols=unknown)
        return known


class UpstoxLivePrices:
    """`LivePriceSource` over the LTP V3 quote API (one call per 500 stocks)."""

    def __init__(self, client: FileFetcher, isins: Mapping[str, str | None]) -> None:
        self._client = client
        self._instruments = _Instruments(isins)

    def last_prices(self, symbols: Sequence[str]) -> dict[str, Decimal]:
        keys = self._instruments.keys_for(symbols)
        out: dict[str, Decimal] = {}
        for chunk in _chunks(list(keys.items()), MAX_KEYS_PER_CALL):
            joined = quote(",".join(k for _, k in chunk), safe="")
            body = _get_json(self._client, f"{BASE_URL}/market-quote/ltp?instrument_key={joined}")
            out |= _parse_ltp(body, dict(chunk))
        return out


class UpstoxCloseSource:
    """`BackupCloseSource`: Upstox daily candle close (historical, else today's intraday)."""

    def __init__(self, client: FileFetcher, isins: Mapping[str, str | None]) -> None:
        self._client = client
        self._instruments = _Instruments(isins)

    def closes_for(self, symbols: list[str], day: date) -> dict[str, float]:
        out = {}
        for symbol, key in self._instruments.keys_for(symbols).items():
            close = self._close(key, day)
            if close is not None:
                out[symbol] = close
        return out

    def _close(self, key: str, day: date) -> float | None:
        k = quote(key, safe="")
        urls = (
            f"{BASE_URL}/historical-candle/{k}/days/1/{day}/{day}",
            f"{BASE_URL}/historical-candle/intraday/{k}/days/1",  # today's bar, if not yet above
        )
        for url in urls:
            close = _close_on(_get_json(self._client, url), day)
            if close is not None:
                return close
        return None


def _get_json(client: FileFetcher, url: str) -> dict[str, Any]:
    raw = client.get(url)
    if raw is None:
        raise DataSourceError(f"Upstox returned 404 for {url}")
    return parse_body(raw)


def parse_body(raw: bytes) -> dict[str, Any]:
    """Decode an Upstox reply; raises `DataSourceError` unless it says success."""
    # Any: decoded JSON; shape checked by the callers' parsers.
    try:
        body = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DataSourceError(f"Upstox sent invalid JSON: {exc}") from exc
    if not isinstance(body, dict) or body.get("status") != "success":
        raise DataSourceError(f"Upstox error: {str(body)[:200]}")
    return body


def _parse_ltp(body: Mapping[str, Any], keys: Mapping[str, str]) -> dict[str, Decimal]:
    by_key = {k: s for s, k in keys.items()}
    out = {}
    for name, entry in (body.get("data") or {}).items():
        # Response keys look like "NSE_EQ:INFY"; instrument_token is the pipe form we sent.
        symbol = by_key.get(str(entry.get("instrument_token"))) or _ticker(name, keys)
        price = entry.get("last_price")
        if symbol is not None and price is not None and price > 0:
            out[symbol] = Decimal(str(price))
    return out


def _ticker(name: str, keys: Mapping[str, str]) -> str | None:
    ticker = name.partition(":")[2]
    return ticker if ticker in keys else None


def _close_on(body: Mapping[str, Any], day: date) -> float | None:
    for candle in (body.get("data") or {}).get("candles") or []:
        if str(candle[0])[:10] == day.isoformat():
            return float(candle[CLOSE_IDX])
    return None


def _chunks[T](items: list[T], size: int) -> Iterator[list[T]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]
