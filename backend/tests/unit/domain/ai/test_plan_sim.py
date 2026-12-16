from datetime import date, timedelta

import pandas as pd
import pytest

from swing_edge.domain.ai.plan import AiPlan, Entry, PlanLine
from swing_edge.domain.ai.plan_sim import ExitReason, hold_over, hold_until, simulate_plans
from swing_edge.domain.portfolio.momentum import month_ends

DAYS = [d for d in (date(2026, 1, 1) + timedelta(days=i) for i in range(200)) if d.weekday() < 5]
ENDS = month_ends(DAYS)


def line(symbol: str, weight: float, stop: float = 0.2, hold: int = 2) -> PlanLine:
    return PlanLine(symbol, Entry.NEXT_OPEN, weight, stop, hold, "x")


def plan(as_of: date, *lines: PlanLine) -> AiPlan:
    return AiPlan(as_of, "bullish", lines, "m", "h")


def flat(*symbols: str) -> pd.DataFrame:
    return pd.DataFrame(dict.fromkeys(symbols, 100.0), index=DAYS)


def nxt(day: date, k: int = 1) -> date:
    return DAYS[DAYS.index(day) + k]


def hold_end(entry: date, weeks: int) -> date:
    """First trading day on or after `weeks` weeks from the fill."""
    return next(d for d in DAYS if d >= entry + timedelta(weeks=weeks))


def test_weights_cash_and_hold_exit_when_the_weeks_are_over() -> None:
    opens = flat("A", "B")
    entry = nxt(ENDS[0])
    end = hold_end(entry, 2)
    opens.loc[end:, "A"] = 110.0  # A +10% at the open when the 2 weeks end
    plans = [plan(ENDS[0], line("A", 0.3), line("B", 0.2))]
    trades, equity = simulate_plans(plans, opens, opens, DAYS, buy_rate=0.0, sell_rate=0.0)
    a = next(t for t in trades if t.symbol == "A")
    assert a.entry_day == entry and a.exit_day == end and a.reason is ExitReason.HOLD
    assert a.ret == pytest.approx(0.10) and a.hold_weeks == 2
    assert equity.iloc[-1] == pytest.approx(1 + 0.3 * 0.10)  # 50% cash earned nothing


def test_three_week_hold_survives_a_later_plan_that_lists_the_stock_again() -> None:
    opens = flat("A")
    plans = [plan(DAYS[10], line("A", 0.3, hold=3)), plan(DAYS[15], line("A", 0.3))]
    trades, _ = simulate_plans(plans, opens, opens, DAYS, buy_rate=0.0, sell_rate=0.0)
    assert [t.exit_day for t in trades] == [hold_end(DAYS[11], 3)]  # held, not bought twice


def test_stop_sells_at_the_next_open_with_gap() -> None:
    closes = flat("A")
    opens = flat("A")
    hit = nxt(ENDS[0], 6)
    closes.loc[hit:, "A"] = 75.0  # -25% close, below a 20% stop (80)
    opens.loc[nxt(hit) :, "A"] = 70.0  # gap down the next morning
    trades, _ = simulate_plans(
        [plan(ENDS[0], line("A", 0.3))], opens, closes, DAYS, buy_rate=0.0, sell_rate=0.0
    )
    t = trades[0]
    assert t.reason is ExitReason.STOP and t.exit_day == nxt(hit)
    assert t.ret == pytest.approx(-0.30)  # filled at the 70 open, not at the 80 stop
    assert t.stop_price == pytest.approx(0.8 * t.entry_price) and t.exit_price == 70.0


def test_open_position_marked_at_last_close_and_costs() -> None:
    opens = flat("A")
    closes = flat("A")
    closes.loc[DAYS[-1], "A"] = 120.0
    trades, equity = simulate_plans(  # bought 4 days before the end: the 2 weeks are not over
        [plan(DAYS[-5], line("A", 0.3))], opens, closes, DAYS, buy_rate=0.01, sell_rate=0.0
    )
    t = trades[0]
    assert t.reason is ExitReason.OPEN and t.exit_day == DAYS[-1] and t.ret == pytest.approx(0.20)
    assert equity.iloc[-1] == pytest.approx(0.7 + 0.3 * (1 - 0.01) * 1.2)


def test_skip_lines_and_held_stock_not_bought_twice() -> None:
    opens = flat("A", "B")
    skip = PlanLine("B", Entry.SKIP, 0.0, None, None, "results")
    plans = [plan(DAYS[10], line("A", 0.3, hold=3), skip), plan(DAYS[14], line("A", 0.3))]
    trades, _ = simulate_plans(plans, opens, opens, DAYS, buy_rate=0.0, sell_rate=0.0)
    assert [t.symbol for t in trades] == ["A"]


def test_no_plans() -> None:
    trades, equity = simulate_plans([], flat("A"), flat("A"), DAYS, buy_rate=0.0, sell_rate=0.0)
    assert trades == [] and equity.empty


def test_swing_hold_ends_on_the_day_not_at_the_next_plan() -> None:
    opens = flat("A")
    first = plan(DAYS[10], line("A", 0.3, hold=2))
    trades, _ = simulate_plans([first], opens, opens, DAYS, buy_rate=0.0, sell_rate=0.0, swing=True)
    a = trades[0]
    assert a.reason is ExitReason.HOLD and a.entry_day == DAYS[11]
    assert a.exit_day == a.entry_day + timedelta(days=14)


def test_swing_caps_open_positions_and_cools_down_after_a_stop() -> None:
    names = [f"S{i}" for i in range(7)]
    opens = flat(*names)
    many = plan(DAYS[10], *[line(n, 0.05, hold=3) for n in names])
    trades, _ = simulate_plans([many], opens, opens, DAYS, buy_rate=0.0, sell_rate=0.0, swing=True)
    assert len(trades) == 5  # SWING_MAX_OPEN
    closes = flat("A")
    closes.loc[DAYS[14] :, "A"] = 50.0  # stop hit on day 14, sold next open
    gap = flat("A")
    gap.loc[DAYS[15] :, "A"] = 50.0
    again = plan(DAYS[20], line("A", 0.1, hold=3))
    both = [plan(DAYS[10], line("A", 0.1, hold=3)), again]
    trades, _ = simulate_plans(both, gap, closes, DAYS, buy_rate=0.0, sell_rate=0.0, swing=True)
    assert [t.reason for t in trades] == [ExitReason.STOP]  # no re-buy inside 30 days


def test_hold_until_is_the_first_day_hold_over_is_true() -> None:
    for entry in (date(2026, 12, 15), date(2026, 1, 31), date(2024, 2, 29)):
        for weeks in (2, 3):
            end = hold_until(entry, weeks)
            assert end == entry + timedelta(days=7 * weeks)
            assert hold_over(entry, end, weeks)
            assert not hold_over(entry, end - timedelta(days=1), weeks)


def test_close_at_the_target_sells_at_the_next_open_even_on_a_gap_up() -> None:
    opens, closes = flat("A"), flat("A")
    hit = nxt(ENDS[0], 3)
    closes.loc[hit:, "A"] = 141.0  # stop 20% means the 2R target is +40%: 140
    opens.loc[nxt(hit) :, "A"] = 150.0  # gaps above the target the next morning
    trades, _ = simulate_plans(
        [plan(ENDS[0], line("A", 0.3, hold=3))], opens, closes, DAYS, buy_rate=0.0, sell_rate=0.0
    )
    t = trades[0]
    assert t.reason is ExitReason.TARGET and t.exit_day == nxt(hit)
    assert t.target_price == pytest.approx(140.0) and t.ret == pytest.approx(0.50)


def test_a_close_just_under_the_target_keeps_the_trade_open_until_the_hold_ends() -> None:
    opens, closes = flat("A"), flat("A")
    closes.loc[nxt(ENDS[0], 3) :, "A"] = 139.9
    trades, _ = simulate_plans(
        [plan(ENDS[0], line("A", 0.3, hold=2))], opens, closes, DAYS, buy_rate=0.0, sell_rate=0.0
    )
    assert trades[0].reason is ExitReason.HOLD
