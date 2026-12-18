"""Live prices for stocks shown on screen (ADR 0015). Display only: fills nothing."""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session, sessionmaker

from swing_edge.core.clock import Clock, SystemClock, to_ist
from swing_edge.core.config import Settings
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.live.rules import market_hours
from swing_edge.entrypoints.upstox_wiring import live_price_source

log = get_logger(__name__)
MAX_SCREEN_SYMBOLS = 500  # one Upstox LTP call


def screen_prices(
    settings: Settings,
    sessions: sessionmaker[Session],
    symbols: Sequence[str],
    clock: Clock | None = None,
) -> tuple[dict[str, Decimal], datetime]:
    """Live prices and their time; empty when the market is shut or no source is set."""
    now = to_ist((clock or SystemClock()).now())
    wanted = sorted({s for s in symbols if s})[:MAX_SCREEN_SYMBOLS]
    if not wanted or not settings.live_watch or not market_hours(now):
        return {}, now
    try:
        with live_price_source(settings, sessions) as live:
            return ({} if live is None else live.last_prices(wanted)), now
    except DataSourceError as exc:
        log.warning("screen_prices_failed", error=str(exc))
        return {}, now
