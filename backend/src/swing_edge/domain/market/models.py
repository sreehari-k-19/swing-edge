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
