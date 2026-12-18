"""Live paper watch routes (ADR 0015). Read only: the watcher runs by itself, no orders."""

from decimal import Decimal

from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from swing_edge.core.clock import SystemClock, to_ist
from swing_edge.core.config import Settings
from swing_edge.domain.live.book import cash, closed_trades, open_positions
from swing_edge.domain.live.rules import LIVE_CAPITAL, SWING_LANE, V2_LANE, market_hours
from swing_edge.entrypoints.api.schemas import (
    LiveBookOut,
    LiveLaneOut,
    LivePositionOut,
    LivePricesOut,
    LiveStatusOut,
    LiveTradeOut,
)
from swing_edge.entrypoints.live_watcher import LiveWatcher
from swing_edge.entrypoints.screen_prices import screen_prices
from swing_edge.infrastructure.persistence.repositories import SqlLiveLedgerRepository

LANE_NAMES = {V2_LANE: "Live v2 card (paper)", SWING_LANE: "Live AI swing (paper)"}


def add_live_routes(
    app: FastAPI, sessions: sessionmaker[Session], watcher: LiveWatcher, settings: Settings
) -> None:
    @app.get("/live/prices", response_model=LivePricesOut)
    def live_prices(symbols: str = "") -> LivePricesOut:
        """Live prices for a comma-separated symbol list. Display only."""
        prices, at = screen_prices(settings, sessions, symbols.split(","))
        return LivePricesOut(prices={s: str(p) for s, p in prices.items()}, at=at)

    @app.get("/live/status", response_model=LiveStatusOut)
    def live_status() -> LiveStatusOut:
        """Is the live watch running, and what did its last poll do?"""
        s = watcher.status()
        return LiveStatusOut(
            running=s.running,
            reason=s.reason,
            market_open=market_hours(to_ist(SystemClock().now())),
            last_poll=s.last_poll,
            last_error=s.last_error,
            watching=s.watching,
        )

    @app.get("/live/book", response_model=LiveBookOut)
    def live_book() -> LiveBookOut:
        """Both live paper lanes: cash, open positions at the last live price, closed trades."""
        fills = SqlLiveLedgerRepository(sessions).fills()
        prices = watcher.status().prices
        lanes = []
        for lane, name in LANE_NAMES.items():
            held = open_positions(fills, lane)
            money = cash(fills, lane, LIVE_CAPITAL)
            marks = {s: prices.get(s, p.entry_price) for s, p in held.items()}
            equity = money + sum((marks[s] * p.quantity for s, p in held.items()), Decimal(0))
            lanes.append(
                LiveLaneOut(
                    name=name,
                    cash=str(money),
                    equity=str(equity),
                    total=float(equity / LIVE_CAPITAL - 1),
                    fills=sum(f.lane == lane for f in fills),
                    positions=[
                        LivePositionOut(
                            symbol=s,
                            quantity=p.quantity,
                            entry_price=str(p.entry_price),
                            entry_day=p.entry_day,
                            stop_price=None if p.stop_price is None else str(p.stop_price),
                            target_price=None if p.target_price is None else str(p.target_price),
                            last_price=str(prices[s]) if s in prices else None,
                            pnl_pct=float(prices[s] / p.entry_price - 1) if s in prices else None,
                            cost=str(p.entry_price * p.quantity),
                            entry_at=p.entry_at,
                        )
                        for s, p in held.items()
                    ],
                    trades=[
                        LiveTradeOut(
                            symbol=t.symbol,
                            entry_day=t.entry_day,
                            exit_day=t.exit_day,
                            pnl_pct=t.pnl_pct,
                            pnl=f"{t.pnl:.2f}",
                            reason=t.reason,
                            quantity=t.quantity,
                            entry_price=str(t.entry_price),
                            exit_price=str(t.exit_price),
                            cost=str(t.entry_price * t.quantity),
                            entry_at=t.entry_at,
                            exit_at=t.exit_at,
                        )
                        for t in closed_trades(fills, lane)
                    ],
                )
            )
        return LiveBookOut(lanes=lanes)
