"""Upstox 1-minute history (ADR 0011), cached: one file per stock per day, fetched once.

History starts 2022-01-03 (checked 2026-12-15). Read-only Analytics Token.
"""

from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import quote

from swing_edge.core.errors import DataSourceError
from swing_edge.domain.chance.buy_time import MinuteBar
from swing_edge.infrastructure.market_data.http import FileFetcher
from swing_edge.infrastructure.market_data.raw_cache import RawCache
from swing_edge.infrastructure.market_data.upstox import BASE_URL, instrument_key, parse_body

_KIND = "upstox_minutes"
_SUFFIX = ".json"


class UpstoxMinuteSource:
    """`MinuteBarSource` over the V3 historical candle API."""

    def __init__(
        self,
        client: FileFetcher,
        isins: Mapping[str, str | None],
        cache: RawCache,
        *,
        today: date,
    ) -> None:
        self._client, self._isins, self._cache, self._today = client, isins, cache, today

    def bars_for(self, symbol: str, day: date) -> list[MinuteBar]:
        isin = self._isins.get(symbol)
        if not isin:
            return []
        kind = f"{_KIND}/{symbol}"
        raw = self._cache.read(kind, day, _SUFFIX)
        if raw is None:
            key = quote(instrument_key(isin), safe="")
            url = f"{BASE_URL}/historical-candle/{key}/minutes/1/{day}/{day}"
            raw = self._client.get(url)
            if raw is None:
                raise DataSourceError(f"Upstox returned 404 for {url}")
            bars = _parse(raw, day)
            if day < self._today:  # today's bars are not final
                self._cache.write(kind, day, _SUFFIX, raw)
            return bars
        return _parse(raw, day)


def _parse(raw: bytes, day: date) -> list[MinuteBar]:
    candles = (parse_body(raw).get("data") or {}).get("candles") or []
    out = []
    try:
        for c in candles:
            stamp = datetime.fromisoformat(str(c[0]))
            if stamp.date() != day:
                continue
            o, h, low, close = (Decimal(str(v)) for v in c[1:5])
            out.append(MinuteBar(stamp.time(), o, h, low, close, int(c[5])))
    except (IndexError, TypeError, ValueError, ArithmeticError) as exc:
        raise DataSourceError(f"bad Upstox candle: {exc}") from exc
    return sorted(out, key=lambda b: b.at)
