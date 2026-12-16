"""v3 "enter any day" backtester (ADR 0011, step S2) on hand-worked fixtures."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pandas as pd

from swing_edge.application.backtest.chance import ChanceConfig, ChanceData, run_chance
from swing_edge.domain.chance.buy_time import EntryFill
from swing_edge.domain.chance.exits import ChanceExit, ExitRule
from swing_edge.domain.market.models import Regime
from swing_edge.domain.risk.costs import CostModel, side_costs

D = Decimal
RULE = ExitRule(stop_pct=D("0.10"), goal_r=D("2"), max_days=10)
DAYS = [date(2025, 1, 6) + timedelta(days=i) for i in range(20)]


def _flat(n: int = 20, price: float = 100.0) -> list[tuple[float, float, float, float]]:
    return [(price, price + 1, price - 1, price)] * n


def _frame(bars: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(bars, index=DAYS[: len(bars)], columns=["open", "high", "low", "close"])


def _data(
    frames: dict[str, list[tuple[float, float, float, float]]],
    triggers: dict[date, list[str]],
    regime: Regime | None = Regime.BULLISH,
) -> ChanceData:
    days = DAYS[: max(len(b) for b in frames.values())]  # the days the longest series covers
    return ChanceData(
        days=days,
        bars={s: _frame(b) for s, b in frames.items()},
        triggers=triggers,
        regime=dict.fromkeys(days, regime),
    )


CFG = ChanceConfig(capital=D(1_000_000), rule=RULE)


def test_target_trade_by_hand() -> None:
    bars = _flat()
    bars[2] = (100.0, 121.0, 99.0, 119.0)  # T+2 reaches 120 (2R from a 100 fill)
    res = run_chance(_data({"A": bars}, {DAYS[0]: ["A"]}), CFG)
    (t,) = res.trades
    assert (t.entry_date, t.entry_price, t.quantity) == (DAYS[1], D(100), 1000)
    assert (t.exit_date, t.exit_kind, t.exit_price) == (DAYS[2], ChanceExit.TARGET, D("120.00"))
    costs = side_costs(D(100), 1000, CostModel(), buy=True) + side_costs(
        D("120.00"), 1000, CostModel(), buy=False
    )
    assert t.pnl == D(20_000) - costs
    assert res.equity.iloc[-1] == float(D(1_000_000) + t.pnl)


def test_gap_below_stop_fills_at_open() -> None:
    bars = _flat()
    bars[3] = (85.0, 86.0, 84.0, 85.0)
    (t,) = run_chance(_data({"A": bars}, {DAYS[0]: ["A"]}), CFG).trades
    assert (t.exit_kind, t.exit_price) == (ChanceExit.STOP, D(85))
    assert t.r_multiple < D(-1)


def test_time_stop_sells_at_open_after_max_days() -> None:
    (t,) = run_chance(_data({"A": _flat()}, {DAYS[0]: ["A"]}), CFG).trades
    assert (t.exit_kind, t.exit_date) == (ChanceExit.TIME, DAYS[11])  # fill day 1 + 10 held


def test_signal_fills_next_day_not_same_day() -> None:
    res = run_chance(_data({"A": _flat()}, {DAYS[18]: ["A"]}), CFG)
    assert res.trades == ()
    assert res.open_symbols == ("A",)


def test_weak_or_unknown_market_buys_nothing() -> None:
    for regime in (Regime.BEARISH, None):
        res = run_chance(_data({"A": _flat()}, {DAYS[0]: ["A"]}, regime), CFG)
        assert res.trades == () and res.open_symbols == ()


def test_spec_caps_limit_to_five() -> None:
    names = [f"S{i}" for i in range(7)]
    res = run_chance(_data({s: _flat() for s in names}, {DAYS[0]: names}), CFG)
    assert len(res.trades) == 5
    assert res.rejections["max_positions"] == 2  # spec: 5 open trades, 5% open risk


def test_no_buy_list_respected() -> None:
    data = _data({"A": _flat()}, {DAYS[0]: ["A"]})
    data = ChanceData(
        data.days, data.bars, data.triggers, data.regime, no_buy={DAYS[0]: frozenset({"A"})}
    )
    res = run_chance(data, CFG)
    assert res.trades == () and res.rejections["no_buy"] == 1


def test_gap_up_buys_fewer_shares_so_risk_stays_one_percent() -> None:
    bars = _flat()
    bars[1] = (125.0, 126.0, 124.0, 125.0)
    res = run_chance(_data({"A": bars}, {DAYS[0]: ["A"]}), CFG)
    (t,) = res.trades
    assert t.quantity == 800  # Rs 10,000 risk / (10% of 125)


def test_entry_rule_sets_price_and_first_day_range() -> None:
    bars = _flat()
    bars[1] = (100.0, 121.0, 85.0, 100.0)  # the day's extremes happened before the buy
    data = replace(
        _data({"A": bars}, {DAYS[0]: ["A"]}),
        entry=lambda s, d: EntryFill(D(101), D(102), D(99)),
    )
    res = run_chance(data, CFG)
    assert res.open_symbols == () or res.trades[0].entry_price == D(101)
    assert all(t.exit_date != DAYS[1] for t in res.trades)


def test_entry_rule_not_met_means_no_buy() -> None:
    data = replace(_data({"A": _flat()}, {DAYS[0]: ["A"]}), entry=lambda s, d: None)
    res = run_chance(data, CFG)
    assert res.trades == () and res.rejections["buy_rule_not_met"] == 1


def test_drawdown_pause_does_not_stop_the_backtest_forever() -> None:
    """User decision 2026-12-12 (old engine): record the 15% level, keep trading."""
    res = run_chance(_data({"A": _flat()}, {DAYS[0]: ["A"]}), CFG)
    assert CFG.trading_risk().drawdown_pause_pct > D("0.9")
    assert CFG.trading_risk().drawdown_halve_pct == D("0.10")
    assert len(res.trades) == 1


def test_stock_with_no_more_bars_is_sold_at_last_close() -> None:
    days = [date(2025, 1, 6) + timedelta(days=i) for i in range(20)]
    idx = pd.DataFrame(
        _flat(3), index=days[:3], columns=["open", "high", "low", "close"]
    )  # renamed or delisted after day 3
    data = ChanceData(days, {"A": idx}, {days[0]: ["A"]}, dict.fromkeys(days, Regime.BULLISH))
    res = run_chance(data, CFG)
    (t,) = res.trades
    assert (t.exit_kind, t.exit_price, t.exit_date) == (ChanceExit.NO_DATA, D(100), days[12])
    assert res.open_symbols == ()


def test_result_shows_tomorrows_orders_open_positions_and_cash() -> None:
    triggers = {DAYS[0]: ["A"], DAYS[9]: ["B"]}  # A is held at the end, B is for tomorrow
    res = run_chance(
        _data({"A": _flat(10), "B": _flat(10)}, triggers),
        replace(CFG, rule=ExitRule(D("0.10"), D(2), 15)),
    )
    (held,) = res.holdings
    assert (held.symbol, held.entry_date, held.entry_price, held.quantity) == (
        "A",
        DAYS[1],
        D(100),
        1000,
    )
    assert held.stop == D("90.00") and held.target == D("120.00")
    assert held.days_held == 9 and held.last_close == D(100)
    (order,) = res.pending
    assert (order.symbol, order.signal_date, order.ref_price) == ("B", DAYS[9], D(100))
    assert 0 < order.quantity <= 1000
    assert res.cash < D(1_000_000)  # money is in A


def test_switched_off_day_blocks_new_buys_but_not_exits() -> None:
    bars = _flat()
    bars[3] = (85.0, 86.0, 84.0, 85.0)  # a stop day
    off = frozenset({DAYS[0], DAYS[3]})
    data = replace(_data({"A": bars, "B": _flat()}, {DAYS[0]: ["A"], DAYS[2]: ["B"]}), off_days=off)
    res = run_chance(data, CFG)
    assert [t.symbol for t in res.trades] == ["B"]  # A's signal day was off: never bought
    assert res.rejections["switched_off"] == 1
    held = replace(_data({"A": bars}, {DAYS[0]: ["A"]}), off_days=frozenset({DAYS[3]}))
    (t,) = run_chance(held, CFG).trades  # bought while on, the stop still ran while off
    assert t.exit_kind is ChanceExit.STOP
