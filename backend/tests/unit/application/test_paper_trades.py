from decimal import Decimal as D

from swing_edge.application.use_cases.paper import fill_card, make_card
from swing_edge.application.use_cases.paper_trades import paper_book
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.domain.risk.costs import CostModel
from tests.unit.application.test_paper import DAYS, P, Paper, stores


def test_book_empty_account() -> None:
    prices, _, _ = stores()
    book = paper_book(Paper(), prices)
    assert book is not None and book.holdings == () and book.closed == ()
    assert book.equity == D(100_000) and book.summary.trades == 0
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
