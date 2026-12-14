"""Pick the Upstox sources when the Analytics Token is set (ADR 0010); otherwise say so."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session, sessionmaker

from swing_edge.application.ports.market_data import BackupCloseSource, LivePriceSource
from swing_edge.core.config import Settings
from swing_edge.core.log import get_logger
from swing_edge.infrastructure.market_data.upstox import (
    UpstoxCloseSource,
    UpstoxLivePrices,
    upstox_client,
)
from swing_edge.infrastructure.market_data.yfinance_closes import YFinanceCloseSource
from swing_edge.infrastructure.persistence.repositories import SqlSymbolRepository

log = get_logger(__name__)


def upstox_token(settings: Settings) -> str | None:
    token = settings.upstox_analytics_token
    value = token.get_secret_value().strip() if token else ""
    return value or None


@contextmanager
def backup_close_source(
    settings: Settings, sessions: sessionmaker[Session]
) -> Iterator[BackupCloseSource]:
    """Upstox daily closes; yfinance (with a warning) when no token is set."""
    token = upstox_token(settings)
    if token is None:
        log.warning("upstox_token_missing", job="validate", fallback="yfinance")
        yield YFinanceCloseSource()
        return
    with upstox_client(token) as client:
        yield UpstoxCloseSource(client, SqlSymbolRepository(sessions).isins())


@contextmanager
def live_price_source(
    settings: Settings, sessions: sessionmaker[Session]
) -> Iterator[LivePriceSource | None]:
    """Upstox live prices, or None when no token is set."""
    token = upstox_token(settings)
    if token is None:
        log.warning("upstox_token_missing", job="entry_check")
        yield None
        return
    with upstox_client(token) as client:
        yield UpstoxLivePrices(client, SqlSymbolRepository(sessions).isins())
