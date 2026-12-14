"""Upstox parsers: doc-shaped JSON plus real replies recorded 2026-12-14 (ADR 0010)."""

import json
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from typing import Any

import httpx
import pytest

from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.market_data.upstox import (
    UpstoxCloseSource,
    UpstoxLivePrices,
    upstox_client,
)

ISINS: dict[str, str | None] = {
    "INFY": "INE009A01021",
    "TCS": "INE467B01029",
    "NOISIN": None,
}
DAY = date(2026, 12, 14)


class FakeFetcher:
    """`FileFetcher` returning canned JSON by URL substring; records every URL asked."""

    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes
        self.urls: list[str] = []

    def get(self, url: str) -> bytes | None:
        self.urls.append(url)
        for part, body in self.routes.items():
            if part in url:
                return None if body is None else json.dumps(body).encode()
        raise AssertionError(f"unexpected url {url}")


def ltp_body() -> dict[str, Any]:
    return {
        "status": "success",
        "data": {
            "NSE_EQ:INFY": {
                "last_price": 1612.5,
                "instrument_token": "NSE_EQ|INE009A01021",
                "ltq": 5,
                "volume": 1000,
                "cp": 1600.0,
            },
            # token in another form: matched by the ticker after the colon
            "NSE_EQ:TCS": {"last_price": 3500, "instrument_token": "NSE_EQ|11536", "cp": 3490},
        },
    }


def candles(*rows: tuple[str, float]) -> dict[str, Any]:
    return {
        "status": "success",
        "data": {"candles": [[f"{d}T00:00:00+05:30", 1, 2, 0.5, c, 100, 0] for d, c in rows]},
    }


def test_live_prices_one_call_with_pipe_keys() -> None:
    fetch = FakeFetcher({"market-quote/ltp": ltp_body()})
    prices = UpstoxLivePrices(fetch, ISINS).last_prices(["INFY", "TCS", "NOISIN"])
    assert prices == {"INFY": D("1612.5"), "TCS": D("3500")}
    [url] = fetch.urls
    assert (
        "/v3/market-quote/ltp?instrument_key=NSE_EQ%7CINE009A01021%2CNSE_EQ%7CINE467B01029" in url
    )


def test_live_prices_error_status_raises() -> None:
    fetch = FakeFetcher({"ltp": {"status": "error", "errors": [{"errorCode": "UDAPI100050"}]}})
    with pytest.raises(DataSourceError, match="Upstox error"):
        UpstoxLivePrices(fetch, ISINS).last_prices(["INFY"])


def test_close_from_historical_candle() -> None:
    fetch = FakeFetcher({"historical-candle/NSE_EQ%7CINE009A01021": candles((str(DAY), 1610.0))})
    assert UpstoxCloseSource(fetch, ISINS).closes_for(["INFY"], DAY) == {"INFY": 1610.0}
    assert fetch.urls[0].endswith("/days/1/2026-12-14/2026-12-14")


def test_close_falls_back_to_intraday_for_today() -> None:
    fetch = FakeFetcher(
        {
            "intraday/NSE_EQ%7CINE009A01021": candles((str(DAY), 1611.0)),
            "historical-candle/NSE_EQ%7CINE009A01021": candles(),  # today not there yet
        }
    )
    assert UpstoxCloseSource(fetch, ISINS).closes_for(["INFY"], DAY) == {"INFY": 1611.0}
    assert len(fetch.urls) == 2


def test_close_ignores_other_days_and_unknown_isin() -> None:
    fetch = FakeFetcher({"NSE_EQ%7CINE009A01021": candles(("2026-12-11", 1500.0))})
    assert UpstoxCloseSource(fetch, ISINS).closes_for(["INFY", "NOISIN"], DAY) == {}


def test_404_raises() -> None:
    fetch = FakeFetcher({"ltp": None})
    with pytest.raises(DataSourceError, match="404"):
        UpstoxLivePrices(fetch, ISINS).last_prices(["INFY"])


def test_client_sends_bearer_token() -> None:
    seen: list[httpx.Headers] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers)
        return httpx.Response(200, json=ltp_body())

    with upstox_client("tok", httpx.MockTransport(handler)) as client:
        UpstoxLivePrices(client, ISINS).last_prices(["INFY"])
    assert seen[0]["Authorization"] == "Bearer tok"


FIXTURES = Path(__file__).parents[2] / "fixtures"


def recorded(name: str) -> Any:
    return json.loads((FIXTURES / f"upstox_{name}.json").read_text())


def test_recorded_ltp_reply() -> None:
    """Real LTP V3 reply (2026-12-14): keys "NSE_EQ:TCS", token "NSE_EQ|<ISIN>"."""
    fetch = FakeFetcher({"market-quote/ltp": recorded("ltp")})
    prices = UpstoxLivePrices(fetch, ISINS).last_prices(["INFY", "TCS"])
    assert prices == {"INFY": D("1189.2"), "TCS": D("2614.5")}


def test_recorded_candles_match_nse_close() -> None:
    """Real candles: 2026-12-11 close 1204.0 equals the NSE bhavcopy close; intraday = today."""
    hist = FakeFetcher({"historical-candle": recorded("hist")})
    assert UpstoxCloseSource(hist, ISINS).closes_for(["INFY"], date(2026, 12, 11)) == {
        "INFY": 1204.0
    }
    intraday = FakeFetcher(
        {"intraday": recorded("intraday"), "historical-candle": {"status": "success", "data": {}}}
    )
    assert UpstoxCloseSource(intraday, ISINS).closes_for(["INFY"], DAY) == {"INFY": 1189.2}
