"""Trade book routes (paper and real): budget, holdings with P&L, trades, fills. Formatting only."""

from decimal import Decimal

from fastapi import FastAPI, HTTPException

from swing_edge.application.ports.repositories import (
    JournalRepository,
    PaperRepository,
    PriceRepository,
)
from swing_edge.application.use_cases.paper_trades import (
    Holding,
    TradeBook,
    paper_book,
    real_book,
)
from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.portfolio.paper_trades import ClosedTrade, PaperFill
from swing_edge.domain.risk.costs import CostModel
from swing_edge.entrypoints.api.schemas import (
    ClosedTradeOut,
    HoldingOut,
    PaperFillOut,
    TradeBookOut,
    TradeSummaryOut,
)


def add_trade_book_routes(
    app: FastAPI,
    paper: PaperRepository,
    journal: JournalRepository,
    prices: PriceRepository,
    real_budget: Decimal | None,
) -> None:
    @app.get("/paper/book", response_model=TradeBookOut)
    def paper_view() -> TradeBookOut:
        """Paper budget, holdings with buy price and P&L, closed trades and every fill."""
        book = paper_book(paper, prices)
        if book is None:
            raise HTTPException(404, "no paper account or no price data")
        return _book(book)

    @app.get("/real/book", response_model=TradeBookOut)
    def real_view() -> TradeBookOut:
        """The same view for real trades you logged (`journal add`); costs are estimated."""
        try:
            book = real_book(journal, prices, real_budget, CostModel())
        except InvalidModelError as exc:
            raise HTTPException(409, str(exc)) from exc
        if book is None:
            raise HTTPException(404, "no price data")
        return _book(book)


def _money(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _book(b: TradeBook) -> TradeBookOut:
    s = b.summary
    return TradeBookOut(
        kind=b.kind.value,
        as_of=b.as_of,
        budget=_money(b.budget),
        cash=_money(b.cash),
        invested=str(b.invested),
        equity=str(b.equity),
        used_pct=b.used_pct,
        return_pct=b.return_pct,
        total_pnl=str(b.total_pnl),
        unrealised_pnl=str(b.unrealised_pnl),
        costs_estimated=b.costs_estimated,
        holdings=[_holding(h) for h in b.holdings],
        closed=[_trade(t) for t in b.closed],
        summary=TradeSummaryOut(
            trades=s.trades,
            wins=s.wins,
            losses=s.losses,
            win_rate=s.win_rate,
            realised_pnl=str(s.realised_pnl),
            costs=str(s.costs),
            best=_trade(s.best) if s.best else None,
            worst=_trade(s.worst) if s.worst else None,
        ),
        fills=[_fill(f) for f in b.fills],
    )


def _holding(h: Holding) -> HoldingOut:
    return HoldingOut(
        symbol=h.symbol,
        quantity=h.quantity,
        buy_date=h.buy_date,
        buy_price=str(h.buy_price),
        last_price=str(h.last_price),
        value=str(h.value),
        pnl=str(h.pnl),
        pnl_pct=h.pnl_pct,
        weight=h.weight,
        days_held=h.days_held,
        cost=str(h.buy_price * h.quantity),
    )


def _trade(t: ClosedTrade) -> ClosedTradeOut:
    return ClosedTradeOut(
        symbol=t.symbol,
        quantity=t.quantity,
        buy_date=t.buy_date,
        buy_price=str(t.buy_price),
        sell_date=t.sell_date,
        sell_price=str(t.sell_price),
        days_held=t.days_held,
        costs=str(t.costs),
        pnl=str(t.pnl),
        pnl_pct=t.pnl_pct,
        won=t.won,
        cost=str(t.buy_price * t.quantity),
    )


def _fill(f: PaperFill) -> PaperFillOut:
    return PaperFillOut(
        fill_date=f.fill_date,
        card_date=f.card_date,
        symbol=f.symbol,
        side=f.side.value,
        quantity=f.quantity,
        price=str(f.price),
        value=str(f.value),
        costs=str(f.costs),
    )
