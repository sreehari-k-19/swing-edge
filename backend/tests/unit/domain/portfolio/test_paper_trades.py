from datetime import date
from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st

from swing_edge.domain.portfolio.paper_trades import (
    PaperFill,
    Side,
    fill_gap,
    open_lot_pnl,
    round_trips,
    trade_summary,
)

JAN1, FEB1, MAR1 = date(2027, 1, 1), date(2027, 2, 1), date(2027, 3, 1)


def buy(day: date, symbol: str, qty: int, price: str, costs: str = "10") -> PaperFill:
    return PaperFill(day, day, symbol, Side.BUY, qty, D(price), D(costs))


def sell(day: date, symbol: str, qty: int, price: str, costs: str = "12") -> PaperFill:
    return PaperFill(day, day, symbol, Side.SELL, qty, D(price), D(costs))


def test_buy_then_sell_is_one_closed_trade_with_costs() -> None:
    closed, lots = round_trips([buy(JAN1, "A", 10, "100"), sell(FEB1, "A", 10, "110")])
    assert lots == []
    [t] = closed
    assert (t.buy_date, t.sell_date, t.days_held) == (JAN1, FEB1, 31)
    assert t.gross_pnl == D("100") and t.costs == D("22") and t.pnl == D("78")
    assert t.pnl_pct == pytest.approx(0.078)  # on the buy value of Rs 1,000
    assert t.won


def test_partial_sell_splits_costs_and_keeps_an_open_lot() -> None:
    closed, lots = round_trips([buy(JAN1, "A", 10, "100", "10"), sell(FEB1, "A", 4, "90", "4")])
    [t] = closed
    assert t.quantity == 4 and t.costs == D("8") and t.pnl == D("-48") and not t.won
    [lot] = lots
    assert lot.quantity == 6 and lot.buy_price == D("100") and lot.costs == D("6")


def test_fifo_across_two_buys() -> None:
    fills = [
        buy(JAN1, "A", 5, "100", "0"),
        buy(FEB1, "A", 5, "120", "0"),
        sell(MAR1, "A", 7, "130", "0"),
    ]
    closed, lots = round_trips(fills)
    assert [(t.buy_price, t.quantity) for t in closed] == [(D("100"), 5), (D("120"), 2)]
    assert [(lot.buy_price, lot.quantity) for lot in lots] == [(D("120"), 3)]


def test_sell_without_a_buy_is_an_error() -> None:
    with pytest.raises(ValueError, match="sell of 5 A"):
        round_trips([sell(JAN1, "A", 5, "100")])


def test_open_lot_pnl_and_summary() -> None:
    closed, lots = round_trips(
        [
            buy(JAN1, "A", 10, "100"),
            sell(FEB1, "A", 10, "110"),
            buy(JAN1, "B", 10, "100"),
            sell(FEB1, "B", 10, "95"),
            buy(FEB1, "C", 10, "50"),
        ]
    )
    pnl, pct = open_lot_pnl(lots[0], D("55"))
    assert pnl == D("40") and pct == pytest.approx(0.08)  # 50 gain minus 10 buy costs
    s = trade_summary(closed)
    assert (s.trades, s.wins, s.losses) == (2, 1, 1) and s.win_rate == 0.5
    assert s.realised_pnl == D("78") + D("-72")
    assert s.best is not None and s.best.symbol == "A" and s.worst is not None
    assert trade_summary([]).win_rate is None


@given(
    st.lists(
        st.tuples(st.integers(1, 50), st.integers(1, 500), st.integers(1, 500)),
        min_size=1,
        max_size=8,
    )
)
def test_quantities_always_balance(rows: list[tuple[int, int, int]]) -> None:
    """Bought = sold (closed) + still held, for any buys followed by part-sells."""
    fills = [buy(JAN1, "A", q, str(p)) for q, p, _ in rows]
    total = sum(q for q, _, _ in rows)
    to_sell = total // 2
    fills.append(sell(FEB1, "A", to_sell, str(rows[0][2])))
    closed, lots = round_trips(fills)
    assert sum(t.quantity for t in closed) == to_sell
    assert sum(t.quantity for t in closed) + sum(lot.quantity for lot in lots) == total


def test_fill_gap() -> None:
    assert fill_gap(D("100"), D("101.5")) == pytest.approx(0.015)
    assert fill_gap(D("0"), D("10")) is None
