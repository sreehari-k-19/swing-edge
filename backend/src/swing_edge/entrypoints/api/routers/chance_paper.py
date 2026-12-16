"""v3 paper lane routes (ADR 0011). One write action: the Start/Stop switch. No orders."""

from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from sqlalchemy.orm import Session, sessionmaker

from swing_edge.application.backtest.prepare import Stores
from swing_edge.application.use_cases.chance_paper import ChanceBook, chance_book
from swing_edge.core.clock import SystemClock, market_date
from swing_edge.entrypoints.api.schemas import (
    ChanceBookOut,
    ChanceHoldingOut,
    ChanceOrderOut,
    ChanceSwitchIn,
    ChanceTradeOut,
)
from swing_edge.infrastructure.persistence.repositories import (
    SqlBanRepository,
    SqlChancePaperRepository,
    SqlEventRepository,
    SqlFundamentalsRepository,
    SqlIndexRepository,
    SqlPriceRepository,
    SqlSurveillanceRepository,
    SqlUniverseRepository,
)

SWITCH_HEADER = "v3-switch"


class ChanceBookCache:
    """The replay is heavy, so keep it per latest data day and switch state."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions
        self._key: tuple[object, ...] | None = None
        self._book: ChanceBook | None = None

    def get(self) -> ChanceBook | None:
        s = self._sessions
        repo, prices = SqlChancePaperRepository(s), SqlPriceRepository(s)
        account = repo.account()
        key = (account, prices.latest_trade_date(), tuple(repo.switches()))
        if key != self._key:
            stores = Stores(
                prices,
                SqlUniverseRepository(s),
                SqlIndexRepository(s),
                SqlEventRepository(s),
                SqlBanRepository(s),
            )
            self._book = chance_book(
                repo, stores, SqlFundamentalsRepository(s).sectors(), SqlSurveillanceRepository(s)
            )
            self._key = key
        return self._book


def add_chance_paper_routes(
    app: FastAPI, sessions: sessionmaker[Session], cache: ChanceBookCache
) -> None:
    @app.get("/v3/book", response_model=ChanceBookOut)
    def v3_book() -> ChanceBookOut:
        """The v3 paper account: card for the next open, holdings, closed trades. Research."""
        book = cache.get()
        if book is None:
            raise HTTPException(404, "no v3 paper account or no price data")
        return _out(book)

    @app.post("/v3/switch", response_model=ChanceSwitchIn)
    def v3_switch(
        body: ChanceSwitchIn, x_swing_edge: Annotated[str | None, Header()] = None
    ) -> ChanceSwitchIn:
        """Start or stop new v3 buys. The header stops other web pages from sending it."""
        if x_swing_edge != SWITCH_HEADER:
            raise HTTPException(403, "missing X-Swing-Edge header")
        repo = SqlChancePaperRepository(sessions)
        if repo.account() is None:
            raise HTTPException(404, "no v3 paper account")
        repo.set_enabled(market_date(SystemClock().now()), body.enabled)
        return body


def _out(book: ChanceBook) -> ChanceBookOut:
    return ChanceBookOut(
        as_of=book.as_of,
        capital=str(book.capital),
        cash=str(book.cash),
        equity=str(book.equity),
        return_pct=book.return_pct,
        enabled=book.enabled,
        holdings=[
            ChanceHoldingOut(
                symbol=h.symbol,
                entry_date=h.entry_date,
                entry_price=str(h.entry_price),
                quantity=h.quantity,
                stop=str(h.stop),
                target=str(h.target),
                days_held=h.days_held,
                last_close=str(h.last_close),
                pnl=str((h.last_close - h.entry_price) * h.quantity),
                cost=str(h.entry_price * h.quantity),
            )
            for h in book.holdings
        ],
        pending=[
            ChanceOrderOut(
                symbol=o.symbol,
                quantity=o.quantity,
                signal_date=o.signal_date,
                ref_price=str(o.ref_price),
            )
            for o in book.pending
        ],
        trades=[
            ChanceTradeOut(
                symbol=t.symbol,
                entry_date=t.entry_date,
                exit_date=t.exit_date,
                exit_kind=t.exit_kind.value,
                pnl=str(t.pnl),
                r_multiple=float(t.r_multiple),
                quantity=t.quantity,
                entry_price=str(t.entry_price),
                exit_price=str(t.exit_price),
                cost=str(t.entry_price * t.quantity),
            )
            for t in reversed(book.trades)
        ],
        rejections=dict(book.rejections),
    )
