"""Background live paper watch inside the API process (ADR 0015). Paper only, no orders."""

import threading
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session, sessionmaker

from swing_edge.application.ports.market_data import LivePriceSource
from swing_edge.application.use_cases.live_watch import live_tick
from swing_edge.core.clock import Clock, SystemClock, to_ist
from swing_edge.core.config import Settings
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.live.rules import MIN_POLL_SECONDS
from swing_edge.domain.risk.costs import CostModel
from swing_edge.entrypoints.upstox_wiring import live_price_source, upstox_token
from swing_edge.infrastructure.persistence.repositories import (
    SqlLiveLedgerRepository,
    SqlPaperRepository,
    SqlPriceRepository,
    SqlSwingPlanRepository,
)

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class LiveStatus:
    running: bool
    reason: str  # why it is not running, or what the last tick did
    last_poll: datetime | None
    last_error: str | None
    watching: int
    prices: Mapping[str, Decimal]


def _off(reason: str) -> LiveStatus:
    return LiveStatus(False, reason, None, None, 0, {})


class LiveWatcher:
    """Polls live prices while the server is on; stops with it."""

    def __init__(
        self, settings: Settings, sessions: sessionmaker[Session], clock: Clock | None = None
    ) -> None:
        self._settings, self._sessions = settings, sessions
        self._clock = clock or SystemClock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._status = _off("not started")

    def start(self) -> None:
        if not self._settings.live_watch:
            self._set(_off("off (SWING_LIVE_WATCH=false)"))
        elif upstox_token(self._settings) is None:
            self._set(_off("off: no Upstox token (SWING_UPSTOX_ANALYTICS_TOKEN)"))
        else:
            self._thread = threading.Thread(target=self._run, name="live-watch", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def status(self) -> LiveStatus:
        with self._lock:
            return self._status

    def _set(self, status: LiveStatus) -> None:
        with self._lock:
            self._status = status

    def _run(self) -> None:
        poll = max(MIN_POLL_SECONDS, self._settings.live_poll_seconds)
        with live_price_source(self._settings, self._sessions) as live:
            if live is None:
                self._set(_off("off: no Upstox token"))
                return
            while not self._stop.is_set():
                self._one(live)
                self._stop.wait(poll)

    def _one(self, live: LivePriceSource) -> None:
        now = to_ist(self._clock.now())
        prices_repo = SqlPriceRepository(self._sessions)
        latest = prices_repo.latest_trade_date()
        closes = (
            {s: Decimal(str(v)) for s, v in prices_repo.closes_on(latest).items()}
            if latest is not None
            else {}
        )
        try:
            tick = live_tick(
                now,
                paper=SqlPaperRepository(self._sessions),
                swing=SqlSwingPlanRepository(self._sessions),
                ledger=SqlLiveLedgerRepository(self._sessions),
                live=live,
                last_closes=closes,
                latest_day=latest,
                costs=CostModel(),
            )
        except DataSourceError as exc:
            log.warning("live_watch_failed", error=str(exc))
            self._set(LiveStatus(True, "price source failed; will retry", now, str(exc), 0, {}))
            return
        for f in tick.fills:
            log.info(
                "live_paper_fill",
                lane=f.lane,
                symbol=f.symbol,
                side=f.side.value,
                price=str(f.price),
            )
        self._set(LiveStatus(True, tick.note, now, None, len(tick.prices), tick.prices))
