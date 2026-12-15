from datetime import date, timedelta
from decimal import Decimal

import pandas as pd

from swing_edge.application.backtest.chance import ChanceData
from swing_edge.application.ports.repositories import ChanceAccount
from swing_edge.application.use_cases.chance_paper import run_paper_lane
from swing_edge.domain.market.models import Regime

D = Decimal
DAYS = [date(2026, 12, 14) + timedelta(days=i) for i in range(10)]
ACCOUNT = ChanceAccount(DAYS[0], D(1_000_000))


def _bars(price: float = 100.0) -> pd.DataFrame:
    rows = [(price, price + 1, price - 1, price)] * len(DAYS)
    return pd.DataFrame(rows, index=DAYS, columns=["open", "high", "low", "close"])


def _data(triggers: dict[date, list[str]]) -> ChanceData:
    return ChanceData(
        days=DAYS,
        bars={"A": _bars(), "B": _bars()},
        triggers=triggers,
        regime=dict.fromkeys(DAYS, Regime.BULLISH),
    )


def test_account_start_has_no_trades_only_tomorrows_card() -> None:
    book = run_paper_lane(ACCOUNT, [], _data({DAYS[-1]: ["A"]}), {})
    assert book.holdings == () and book.trades == ()
    (order,) = book.pending
    assert order.symbol == "A" and order.signal_date == DAYS[-1]
    assert book.cash == D(1_000_000) and book.equity == D(1_000_000)
    assert book.enabled is True and book.as_of == DAYS[-1]


def test_holding_cash_and_marked_equity_after_a_buy() -> None:
    book = run_paper_lane(ACCOUNT, [], _data({DAYS[0]: ["A"]}), {})
    (held,) = book.holdings
    assert held.symbol == "A" and held.quantity > 0
    assert book.cash < D(1_000_000)  # money is in the stock
    assert book.equity == book.cash + held.last_close * held.quantity  # marked at the close
    assert book.return_pct < 0.0  # only the buy costs so far, price is flat


def test_stop_switch_blocks_new_buys_and_is_reported() -> None:
    switches = [(DAYS[0], False)]
    book = run_paper_lane(ACCOUNT, switches, _data({DAYS[0]: ["A"], DAYS[3]: ["B"]}), {})
    assert book.holdings == () and book.pending == () and book.enabled is False
    assert book.rejections["switched_off"] == 2
    again = run_paper_lane(ACCOUNT, [*switches, (DAYS[2], True)], _data({DAYS[3]: ["B"]}), {})
    assert again.enabled is True and [h.symbol for h in again.holdings] == ["B"]


def test_asm_gsm_stocks_are_not_bought() -> None:
    restricted = {DAYS[0]: frozenset({"A"})}
    book = run_paper_lane(ACCOUNT, [], _data({DAYS[0]: ["A"]}), restricted)
    assert book.holdings == () and book.rejections["no_buy"] == 1


def test_equity_starts_at_capital_and_is_daily() -> None:
    book = run_paper_lane(ACCOUNT, [], _data({}), {})
    assert list(book.equity_curve.index) == DAYS


def test_days_replayed_is_zero_before_any_price_data() -> None:
    empty = ChanceData(days=[], bars={}, triggers={}, regime={})
    book = run_paper_lane(ACCOUNT, [], empty, {})
    assert book.days == 0 and book.equity == D(1_000_000) and book.cash == D(1_000_000)
    assert run_paper_lane(ACCOUNT, [], _data({}), {}).days == len(DAYS)
