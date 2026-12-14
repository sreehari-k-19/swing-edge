from decimal import Decimal as D

import pytest

from swing_edge.application.use_cases.paper import fill_card, make_card
from swing_edge.application.use_cases.paper_trades import BookKind, paper_book, real_book
from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.journal.fills import Fill
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.domain.risk.costs import CostModel
from tests.unit.application.test_paper import DAYS, P, Paper, stores


def test_book_empty_account() -> None:
    prices, _, _ = stores()
    book = paper_book(Paper(), prices)
    assert book is not None and book.holdings == () and book.closed == ()
    assert book.equity == D(100_000) and book.summary.trades == 0
    assert book.used_pct == 0.0 and book.return_pct == 0.0 and not book.costs_estimated
    assert paper_book(Paper(cash=None), prices) is None


def test_book_after_buy_then_sell() -> None:
    prices, universe, indices = stores()
    paper = Paper()
    costs = CostModel()
    make_card(
        DAYS[250],
        prices=prices,
        universe=universe,
        indices=indices,
        paper=paper,
        params=P,
        costs=costs,
    )
    fill_card(DAYS[251], prices=prices, paper=paper, costs=costs)
    book = paper_book(paper, prices)
    assert book is not None and [h.symbol for h in book.holdings] == ["UP", "MID"]
    up = book.holdings[0]
    assert up.buy_date == DAYS[251] and up.last_price > up.buy_price and up.pnl > 0
    assert up.days_held == (DAYS[-1] - DAYS[251]).days
    assert abs(sum(h.weight for h in book.holdings) + float(book.cash / book.equity) - 1) < 1e-9

    qty = paper.pos["UP"].quantity
    paper.save_card(RebalanceCard(DAYS[280], "bullish", (CardLine("UP", qty, D(1)),), (), ()))
    fill_card(DAYS[281], prices=prices, paper=paper, costs=costs)
    book = paper_book(paper, prices)
    assert book is not None and [h.symbol for h in book.holdings] == ["MID"]
    [trade] = book.closed
    assert (trade.symbol, trade.buy_date, trade.sell_date) == ("UP", DAYS[251], DAYS[281])
    assert trade.won and book.summary.wins == 1 and book.summary.win_rate == 1.0
    assert [f.side.value for f in book.fills] == ["sell", "buy", "buy"]  # newest first


class Journal:
    def __init__(self, fills: list[Fill]) -> None:
        self.rows = fills

    def add_fill(self, fill: Fill) -> None:
        self.rows.append(fill)

    def fills(self) -> list[Fill]:
        return list(self.rows)


def test_real_book_estimates_costs_and_cash() -> None:
    prices, _, _ = stores()
    journal = Journal(
        [
            Fill(DAYS[100], "UP", "buy", 10, D(150)),
            Fill(DAYS[120], "UP", "sell", 4, D(160)),
        ]
    )
    book = real_book(journal, prices, D(10_000), CostModel())
    assert book is not None and book.kind is BookKind.REAL and book.costs_estimated
    [held] = book.holdings
    assert held.quantity == 6 and held.buy_price == D(150)
    [trade] = book.closed
    assert trade.quantity == 4 and trade.costs > 0
    spent = D(1500) + book.fills[1].costs  # fills newest first: [sell, buy]
    received = D(640) - book.fills[0].costs
    assert book.cash == D(10_000) - spent + received
    assert book.used_pct is not None and 0 < book.used_pct < 1


def test_real_book_without_budget_and_bad_history() -> None:
    prices, _, _ = stores()
    book = real_book(Journal([Fill(DAYS[100], "UP", "buy", 1, D(150))]), prices, None, CostModel())
    assert book is not None and book.budget is None and book.cash is None
    assert book.used_pct is None and book.return_pct is None and book.equity == book.invested
    bad = Journal([Fill(DAYS[100], "UP", "sell", 1, D(150))])  # sold what was never logged
    with pytest.raises(InvalidModelError, match="real fills do not add up"):
        real_book(bad, prices, None, CostModel())
