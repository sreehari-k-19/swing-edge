from datetime import date, timedelta

import pandas as pd
import pytest

from swing_edge.domain.ai.plan import AiPlan, Entry, PlanLine
from swing_edge.domain.ai.plan_sim import ExitReason, simulate_plans
from swing_edge.domain.portfolio.momentum import month_ends

DAYS = [d for d in (date(2026, 1, 1) + timedelta(days=i) for i in range(200)) if d.weekday() < 5]
ENDS = month_ends(DAYS)


def line(symbol: str, weight: float, stop: float = 0.2, hold: int = 1) -> PlanLine:
    return PlanLine(symbol, Entry.NEXT_OPEN, weight, stop, hold, "x")


def plan(as_of: date, *lines: PlanLine) -> AiPlan:
    return AiPlan(as_of, "bullish", lines, "m", "h")


def flat(*symbols: str) -> pd.DataFrame:
    return pd.DataFrame(dict.fromkeys(symbols, 100.0), index=DAYS)


def nxt(day: date, k: int = 1) -> date:
    return DAYS[DAYS.index(day) + k]


def test_weights_cash_and_hold_exit_at_the_next_plan() -> None:
    opens = flat("A", "B")
    opens.loc[nxt(ENDS[1]) :, "A"] = 110.0  # A +10% by the second plan's fill
    plans = [plan(ENDS[0], line("A", 0.3), line("B", 0.2)), plan(ENDS[1])]
    trades, equity = simulate_plans(plans, opens, opens, DAYS, buy_rate=0.0, sell_rate=0.0)
    a = next(t for t in trades if t.symbol == "A")
    assert (
        a.entry_day == nxt(ENDS[0]) and a.exit_day == nxt(ENDS[1]) and a.reason is ExitReason.HOLD
    )
    assert a.ret == pytest.approx(0.10)
    assert equity.iloc[-1] == pytest.approx(1 + 0.3 * 0.10)  # 50% cash earned nothing


def test_two_month_hold_survives_the_next_plan() -> None:
    opens = flat("A")
    plans = [plan(ENDS[0], line("A", 0.3, hold=2)), plan(ENDS[1]), plan(ENDS[2])]
    trades, _ = simulate_plans(plans, opens, opens, DAYS, buy_rate=0.0, sell_rate=0.0)
    assert [t.exit_day for t in trades] == [nxt(ENDS[2])]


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


def test_open_position_marked_at_last_close_and_costs() -> None:
    opens = flat("A")
    closes = flat("A")
    closes.loc[DAYS[-1], "A"] = 120.0
    trades, equity = simulate_plans(
        [plan(ENDS[0], line("A", 0.3))], opens, closes, DAYS, buy_rate=0.01, sell_rate=0.0
    )
    t = trades[0]
    assert t.reason is ExitReason.OPEN and t.exit_day == DAYS[-1] and t.ret == pytest.approx(0.20)
    assert equity.iloc[-1] == pytest.approx(0.7 + 0.3 * (1 - 0.01) * 1.2)


def test_skip_lines_and_held_stock_not_bought_twice() -> None:
    opens = flat("A", "B")
    skip = PlanLine("B", Entry.SKIP, 0.0, None, None, "results")
    plans = [plan(ENDS[0], line("A", 0.3, hold=3), skip), plan(ENDS[1], line("A", 0.3))]
    trades, _ = simulate_plans(plans, opens, opens, DAYS, buy_rate=0.0, sell_rate=0.0)
    assert [t.symbol for t in trades] == ["A"]


def test_no_plans() -> None:
    trades, equity = simulate_plans([], flat("A"), flat("A"), DAYS, buy_rate=0.0, sell_rate=0.0)
    assert trades == [] and equity.empty


def test_swing_hold_ends_on_the_day_not_at_the_next_plan() -> None:
    opens = flat("A")
    first = plan(DAYS[10], line("A", 0.3, hold=1))
    trades, _ = simulate_plans([first], opens, opens, DAYS, buy_rate=0.0, sell_rate=0.0, swing=True)
    a = trades[0]
    assert a.reason is ExitReason.HOLD and a.entry_day == DAYS[11]
    assert (a.exit_day.year, a.exit_day.month) == (a.entry_day.year, a.entry_day.month + 1)
    assert a.exit_day.day >= a.entry_day.day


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
