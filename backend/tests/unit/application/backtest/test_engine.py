from datetime import date, timedelta
from decimal import Decimal as D

import pandas as pd
import pytest

from swing_edge.application.backtest.engine import (
    MAX_HOLD_DAYS,
    BacktestConfig,
    BacktestData,
    EntryMode,
    ExitMode,
    run_backtest,
)
from swing_edge.domain.journal.models import ExitReason
from swing_edge.domain.market.events import CorporateEvent, EventKind
from swing_edge.domain.market.models import Regime

DAYS = [date(2024, 1, 1) + timedelta(days=i) for i in range(30)]
T = DAYS[0]  # signal day
# Signal close 100, ATR 4 -> zone 100-101, skip 102; swing low 97 -> stop 96.95; target 109.10
STOP, TARGET = D("96.95"), D("109.10")


def bars(path: dict[int, tuple[float, float, float, float]]) -> pd.DataFrame:
    """Flat 100 everywhere except the days given as (open, high, low, close)."""
    rows = []
    for i, day in enumerate(DAYS):
        o, h, lo, c = path.get(i, (100.0, 100.5, 99.5, 100.0))
        rows.append(
            {
                "date": day,
                "open": o,
                "high": h,
                "low": lo,
                "close": c,
                "volume": 1000.0,
                "sma_20": 99.0,
                "sma_50": 95.0,
                "sma_200": 90.0,
                "rsi_14": 55.0,
                "atr_14": 4.0,
                "vol_sma_20": 900.0,
                "ret_63": 0.1,
                "swing_low_10": 97.0,
            }
        )
    return pd.DataFrame(rows).set_index("date")


def data(path: dict[int, tuple[float, float, float, float]], **overrides: object) -> BacktestData:
    fields: dict[str, object] = {
        "days": DAYS,
        "bars": {"ABC": bars(path)},
        "triggers": {T: ["ABC"]},
        "universe": {d: frozenset({"ABC"}) for d in DAYS},
        "regime": dict.fromkeys(DAYS, Regime.BULLISH),
    }
    fields.update(overrides)
    return BacktestData(**fields)  # type: ignore[arg-type]


def only_trade(path: dict[int, tuple[float, float, float, float]], **kw: object):  # type: ignore[no-untyped-def]
    result = run_backtest(data(path, **kw), BacktestConfig())
    assert len(result.trades) == 1, result.rejections
    return result, result.trades[0].trade


def test_target_hit() -> None:
    result, trade = only_trade({1: (100.5, 101.0, 100.0, 100.8), 3: (104.0, 110.0, 103.0, 109.0)})
    assert trade.entry_price == D("100.5")  # filled at day-1 open, inside the zone
    assert trade.quantity == 1980  # 20% cap binds: 2,00,000 / 101
    assert (trade.exit_reason, trade.exit_price, trade.exit_date) == (
        ExitReason.TARGET,
        TARGET,
        DAYS[3],
    )
    assert trade.r_multiple is not None and D("2.0") < trade.r_multiple < D("2.4")
    assert result.equity.iloc[-1] > 1_000_000
    assert result.stats().trades == 1


def test_gap_through_stop_fills_at_open() -> None:
    _, trade = only_trade({1: (100.0, 100.5, 99.5, 100.0), 2: (94.0, 95.0, 93.0, 94.5)})
    assert (trade.exit_reason, trade.exit_price) == (ExitReason.STOP, D("94.00"))
    assert trade.r_multiple is not None and trade.r_multiple < D(-1)


def test_stop_on_entry_day() -> None:
    _, trade = only_trade({1: (100.0, 100.2, 96.0, 96.5)})
    assert (trade.exit_reason, trade.exit_price, trade.exit_date) == (
        ExitReason.STOP,
        STOP,
        DAYS[1],
    )


def test_time_stop_after_7_days_without_1r() -> None:
    _, trade = only_trade({})
    assert trade.exit_reason is ExitReason.TIME_STOP
    assert (trade.exit_date - DAYS[1]).days == 6  # 7th day held


def test_max_hold_exit_after_1r_progress() -> None:
    path = dict.fromkeys(range(2, 30), (105.0, 105.5, 104.5, 105.0))  # +1R, never 2R
    _, trade = only_trade(path)
    assert trade.exit_reason is ExitReason.MANUAL
    assert (trade.exit_date - DAYS[1]).days == MAX_HOLD_DAYS - 1


@pytest.mark.parametrize(("open_", "reason"), [(102.5, "gap_skip"), (96.0, "opened_below_stop")])
def test_entry_skips(open_: float, reason: str) -> None:
    result = run_backtest(data({1: (open_, open_ + 1, open_ - 1, open_)}), BacktestConfig())
    assert result.trades == ()
    assert result.rejections[reason] == 1


def test_signal_filters() -> None:
    event = CorporateEvent("ABC", DAYS[5], EventKind.RESULTS, DAYS[0])
    cases = {
        "results_in_window": data({}, events=[event]),
        "fno_ban": data({}, bans={T: frozenset({"ABC"})}),
        "not_in_universe": data({}, universe={}),
        "setup_not_allowed_in_regime": data({}, regime=dict.fromkeys(DAYS, Regime.BEARISH)),
        "no_bar": data({}, triggers={T: ["GHOST"]}),
    }
    for reason, d in cases.items():
        result = run_backtest(d, BacktestConfig())
        assert result.trades == (), reason
        assert result.rejections.get(reason, 0) >= 1, (reason, result.rejections)


def test_no_regime_no_orders_and_missing_entry_bar() -> None:
    assert run_backtest(data({}, regime={}), BacktestConfig()).trades == ()
    short = bars({}).iloc[:1]
    result = run_backtest(data({}, bars={"ABC": short}), BacktestConfig())
    assert result.rejections["no_bar_on_entry"] == 1


def test_drawdown_pause_recorded_but_trading_continues() -> None:
    crash = {1: (100.0, 100.5, 99.5, 100.0), 2: (10.0, 11.0, 9.0, 10.0)}  # gap through the stop
    d = data(crash, triggers={T: ["ABC"], DAYS[10]: ["ABC"]})  # next week: no weekly limit
    result = run_backtest(d, BacktestConfig())
    assert result.pause_events == (DAYS[2],)
    assert len(result.trades) == 2  # second signal still traded
    paused = run_backtest(d, BacktestConfig(pause_on_drawdown=True))
    assert len(paused.trades) == 1
    assert paused.rejections.get("drawdown_pause", 0) >= 1


def test_partial_at_target_then_trailing_stop() -> None:
    path = {
        1: (100.5, 101.0, 100.0, 100.8),
        3: (104.0, 110.0, 103.0, 109.0),  # target 109.10 hit: sell half; trail = 109 - 8 = 101
        4: (110.0, 121.0, 109.5, 120.0),  # trail -> 120 - 8 = 112
        5: (119.0, 119.5, 111.0, 112.5),  # low 111 <= 112: rest exits at 112
    }
    config = BacktestConfig(exit_mode=ExitMode.PARTIAL_TRAIL)
    result = run_backtest(data(path), config)
    [ct] = result.trades
    t = ct.trade
    assert t.exit_reason is ExitReason.TRAIL_STOP and t.exit_date == DAYS[5]
    assert t.exit_price == D("110.55")  # (109.10 x 990 + 112 x 990) / 1980
    assert t.r_multiple is not None and t.r_multiple > D(2)


def test_partial_mode_small_position_exits_fully_at_target() -> None:
    path = {1: (100.5, 101.0, 100.0, 100.8), 3: (104.0, 110.0, 103.0, 109.0)}
    config = BacktestConfig(
        capital=D(10_000), exit_mode=ExitMode.PARTIAL_TRAIL, partial_fraction=D("0.01")
    )
    result = run_backtest(data(path), config)
    assert all(t.trade.exit_reason is not ExitReason.TRAIL_STOP for t in result.trades)


def test_trailing_rest_gap_and_max_hold() -> None:
    base = {1: (100.5, 101.0, 100.0, 100.8), 3: (104.0, 110.0, 103.0, 109.0)}
    gap = run_backtest(
        data(base | {4: (95.0, 96.0, 94.0, 95.0)}), BacktestConfig(exit_mode=ExitMode.PARTIAL_TRAIL)
    )
    assert gap.trades[0].trade.exit_reason is ExitReason.TRAIL_STOP  # gap below trail: fill at open
    hold = dict.fromkeys(range(4, 30), (109.5, 110.0, 109.2, 109.6))
    held = run_backtest(
        data(base | hold), BacktestConfig(exit_mode=ExitMode.PARTIAL_TRAIL, max_hold_days=6)
    )
    assert held.trades[0].trade.exit_reason is ExitReason.MANUAL


def _stop_entry(path: dict[int, tuple[float, float, float, float]]):  # type: ignore[no-untyped-def]
    return run_backtest(data(path), BacktestConfig(entry_mode=EntryMode.BUY_STOP))


def test_buy_stop_waits_for_a_move_above_the_signal_high() -> None:
    result = _stop_entry({1: (100.0, 100.5, 99.5, 100.0)})  # never trades above 100.5
    assert result.trades == () and result.rejections["no_trigger"] == 1


def test_buy_stop_fills_at_the_level_not_the_open() -> None:
    result = _stop_entry({1: (100.0, 101.0, 99.8, 100.6), 3: (104.0, 110.0, 103.0, 109.0)})
    assert result.trades[0].trade.entry_price == D("100.55")  # signal high 100.5 + one tick


def test_buy_stop_gap_up_fills_at_the_open_with_fewer_shares() -> None:
    result = _stop_entry({1: (101.5, 101.8, 101.0, 101.6), 3: (104.0, 110.0, 103.0, 109.0)})
    trade = result.trades[0].trade
    assert trade.entry_price == D("101.5")
    assert trade.quantity < 1980  # same rupee risk over a wider stop distance


def test_buy_stop_still_skips_a_big_gap() -> None:
    assert _stop_entry({1: (102.5, 103.0, 102.0, 102.6)}).rejections["gap_skip"] == 1


def test_buy_stop_that_shrinks_to_zero_shares_does_not_trade() -> None:
    from dataclasses import replace  # noqa: PLC0415

    from swing_edge.domain.risk.settings import RiskSettings  # noqa: PLC0415

    config = BacktestConfig(
        capital=D(5_000),  # a one-share card
        entry_mode=EntryMode.BUY_STOP,
        risk=replace(RiskSettings(), max_position_pct=D("0.03")),
    )
    result = run_backtest(data({1: (101.5, 101.8, 101.0, 101.6)}), config)
    assert result.trades == ()
