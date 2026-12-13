from datetime import date
from decimal import Decimal as D

import pandas as pd

from swing_edge.domain.portfolio.momentum import MomentumParams
from swing_edge.domain.portfolio.rebalance import buy_quantity, is_month_end, plan_rebalance
from swing_edge.domain.risk.costs import CostModel

P = MomentumParams(top_n=2, buffer_rank=3)
COSTS = CostModel()
DAY = date(2026, 11, 30)
SCORES = pd.Series({"A": 0.5, "B": 0.4, "C": 0.3, "D": 0.2})
CLOSES = {"A": D(100), "B": D(200), "C": D(50), "D": D(10)}


def plan(holdings: dict[str, int], cash: D, regime: str | None = "bullish"):  # type: ignore[no-untyped-def]
    return plan_rebalance(
        DAY,
        SCORES,
        universe=set(SCORES.index),
        holdings=holdings,
        closes=CLOSES,
        cash=cash,
        params=P,
        costs=COSTS,
        regime=regime,
    )


def test_buy_quantity_never_exceeds_cash() -> None:
    qty = buy_quantity(D(10_000), D(10_000), D(100), COSTS)
    assert qty == 99  # 100 would leave no room for ~0.2% costs
    assert buy_quantity(D(10_000), D(50), D(100), COSTS) == 0
    assert buy_quantity(D(10_000), D(0), D(100), COSTS) == 0


def test_fresh_portfolio_buys_top_two() -> None:
    card = plan({}, D(100_000))
    assert [c.symbol for c in card.buys] == ["A", "B"] and card.sells == ()
    assert card.buys[0].quantity == 498  # 50,000 slot / (100 x 1.0021)
    assert "Paper trading only" in card.text()


def test_keeps_buffer_sells_the_rest() -> None:
    card = plan({"C": 100, "D": 1000}, D(10_000))
    assert [c.symbol for c in card.sells] == ["D"]  # rank 4 > buffer 3
    assert card.keeps == ("C",)  # rank 3, inside the buffer
    assert [c.symbol for c in card.buys] == ["A"]


def test_weak_market_and_no_cash() -> None:
    weak = plan({"C": 100}, D(100_000), regime="bearish")
    assert weak.buys == () and any("Weak market" in n for n in weak.notes)
    broke = plan({}, D(50))
    assert broke.buys == () and len(broke.notes) == 2


def test_is_month_end() -> None:
    assert is_month_end(date(2026, 11, 30))  # Monday; next weekday is 1 Dec
    assert is_month_end(date(2026, 10, 30))  # Friday; next weekday is 2 Nov
    assert not is_month_end(date(2026, 11, 27))


def test_surveillance_stocks_are_not_newly_bought_but_kept() -> None:
    restricted = plan_rebalance(
        DAY,
        SCORES,
        universe=set(SCORES.index),
        holdings={},
        closes=CLOSES,
        cash=D(100_000),
        params=P,
        costs=COSTS,
        regime="bullish",
        restricted=frozenset({"A"}),
    )
    assert [c.symbol for c in restricted.buys] == ["B", "C"]  # C takes A's slot
    assert "Skipped (NSE ASM/GSM surveillance): A" in restricted.notes
    kept = plan_rebalance(
        DAY,
        SCORES,
        universe=set(SCORES.index),
        holdings={"A": 10},
        closes=CLOSES,
        cash=D(100_000),
        params=P,
        costs=COSTS,
        regime="bullish",
        restricted=frozenset({"A"}),
    )
    assert kept.keeps == ("A",) and not kept.sells  # already held: never force-sold
    assert not any("Skipped" in n for n in kept.notes)
