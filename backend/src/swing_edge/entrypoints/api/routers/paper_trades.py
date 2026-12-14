"""Paper trade book routes: holdings with P&L, closed trades, fill log. Formatting only."""

from fastapi import FastAPI, HTTPException

from swing_edge.application.ports.repositories import PaperRepository, PriceRepository
from swing_edge.application.use_cases.paper_trades import Holding, paper_book
from swing_edge.domain.portfolio.paper_trades import ClosedTrade, PaperFill
from swing_edge.entrypoints.api.schemas import (
    ClosedTradeOut,
    HoldingOut,
    PaperBookOut,
    PaperFillOut,
    TradeSummaryOut,
)


def add_paper_trade_routes(app: FastAPI, paper: PaperRepository, prices: PriceRepository) -> None:
    @app.get("/paper/book", response_model=PaperBookOut)
    def book() -> PaperBookOut:
        """Paper holdings with buy price and P&L, closed trades, summary and every fill."""
        b = paper_book(paper, prices)
        if b is None:
            raise HTTPException(404, "no paper account or no price data")
        s = b.summary
        return PaperBookOut(
            as_of=b.as_of,
            capital=str(b.capital),
            cash=str(b.cash),
            equity=str(b.equity),
            return_pct=float(b.equity / b.capital - 1) if b.capital else 0.0,
            unrealised_pnl=str(b.unrealised_pnl),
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
