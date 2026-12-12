"""Market-data source ports."""

from datetime import date
from typing import Protocol

from swing_edge.domain.market.adjustment import CorporateAction
from swing_edge.domain.market.models import Candle, DeliveryRecord, IndexBar


class BhavcopySource(Protocol):
    """Daily end-of-day candles for every listed stock (survivorship-free)."""

    def candles_for(self, day: date) -> list[Candle] | None:
        """Candles for `day`, or None if the exchange published no file (non-trading day).

        Raises `DataSourceError` when the source fails, so a failure is never read as a holiday.
        """
        ...


class ExchangeActionSource(Protocol):
    """Splits and bonuses published by the exchange, for all symbols at once."""

    def actions_between(self, start: date, end: date) -> list[CorporateAction]:
        """Actions with ex-date in [start, end]. Raises `DataSourceError`."""
        ...


class SplitSource(Protocol):
    """Splits and bonuses for one symbol, from an outside source."""

    def splits_for(self, symbol: str) -> list[CorporateAction]:
        """All known actions (empty if none or unknown symbol). Raises `DataSourceError`."""
        ...


class IndexSource(Protocol):
    """Daily closes of every NSE index, including India VIX."""

    def bars_for(self, day: date) -> list[IndexBar] | None:
        """Bars for `day`, or None on a non-trading day. Raises `DataSourceError`."""
        ...


class DeliverySource(Protocol):
    """Daily security-wise delivery position."""

    def delivery_for(self, day: date) -> list[DeliveryRecord] | None:
        """Records for `day`, or None on a non-trading day. Raises `DataSourceError`."""
        ...
