"""Market objects: symbols, daily candles and the market regime."""

import math
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from swing_edge.core.errors import InvalidModelError


class Regime(StrEnum):
    """Market regime from Gate 1 (spec: strategy, Gate 1)."""

    BULLISH = "bullish"
    NEUTRAL = "neutral"
    BEARISH = "bearish"


@dataclass(frozen=True, slots=True)
class Symbol:
    """An NSE equity. `ticker` is the NSE symbol, e.g. `RELIANCE` or `M&M`."""

    ticker: str
    isin: str | None = None
    name: str | None = None
    sector: str | None = None

    def __post_init__(self) -> None:
        validate_ticker(self.ticker)


@dataclass(frozen=True, slots=True)
class Candle:
    """One day of OHLCV for one symbol. Prices are float: they feed indicators, not money maths."""

    symbol: str
    trade_date: date
    open: float
    high: float
    low: float
    close: float
    volume: int
    turnover: float | None = None

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        prices = (self.open, self.high, self.low, self.close)
        if not all(math.isfinite(p) and p > 0 for p in prices):
            raise InvalidModelError(f"{self.symbol} {self.trade_date}: prices must be > 0")
        if self.high < max(self.open, self.close, self.low):
            raise InvalidModelError(f"{self.symbol} {self.trade_date}: high below open/close/low")
        if self.low > min(self.open, self.close):
            raise InvalidModelError(f"{self.symbol} {self.trade_date}: low above open/close")
        if self.volume < 0 or (self.turnover is not None and self.turnover < 0):
            raise InvalidModelError(f"{self.symbol} {self.trade_date}: negative volume/turnover")


def validate_ticker(ticker: str) -> None:
    """Tickers are non-empty, trimmed and upper case, as NSE prints them."""
    if not ticker or ticker != ticker.strip().upper():
        raise InvalidModelError(f"ticker must be non-empty upper case: {ticker!r}")


NIFTY_50 = "NIFTY 50"
NIFTY_200 = "NIFTY 200"
INDIA_VIX = "INDIA VIX"


@dataclass(frozen=True, slots=True)
class IndexBar:
    """One day of an index. `index_name` is canonical upper case, e.g. NIFTY 50, INDIA VIX."""

    index_name: str
    trade_date: date
    open: float
    high: float
    low: float
    close: float

    def __post_init__(self) -> None:
        if not self.index_name or self.index_name != self.index_name.strip().upper():
            raise InvalidModelError(f"index name must be upper case: {self.index_name!r}")
        prices = (self.open, self.high, self.low, self.close)
        if not all(math.isfinite(p) and p > 0 for p in prices):
            raise InvalidModelError(f"{self.index_name} {self.trade_date}: values must be > 0")
        if self.high < max(prices) or self.low > min(prices):
            raise InvalidModelError(f"{self.index_name} {self.trade_date}: bad high/low")


MAX_DELIVERY_PCT = 100.0


@dataclass(frozen=True, slots=True)
class DeliveryRecord:
    """Delivery position for one stock and day (smart-money input)."""

    symbol: str
    trade_date: date
    traded_qty: int
    deliverable_qty: int
    delivery_pct: float

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if not 0 <= self.deliverable_qty <= self.traded_qty:
            raise InvalidModelError(f"{self.symbol} {self.trade_date}: bad delivery quantities")
        if not 0 <= self.delivery_pct <= MAX_DELIVERY_PCT:
            raise InvalidModelError(f"{self.symbol} {self.trade_date}: bad delivery %")


EQUITY_ISIN_PREFIX = "INE"  # Indian company shares; "INF" = mutual fund / ETF units


def is_equity_isin(isin: str | None) -> bool:
    """True for company shares. ETFs and fund units (INF...) are not tradable stocks here."""
    return isin is not None and isin.startswith(EQUITY_ISIN_PREFIX)
