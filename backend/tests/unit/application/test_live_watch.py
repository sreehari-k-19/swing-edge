from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal as D
from zoneinfo import ZoneInfo

import pytest

from swing_edge.application.use_cases.live_watch import live_tick, watchlist
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.ai.plan import AiPlan, Entry, PlanLine
from swing_edge.domain.live.book import LiveFill, open_positions
from swing_edge.domain.live.rules import SWING_LANE, V2_LANE
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.domain.risk.costs import CostModel
from tests.unit.application.test_ai_plans import Plans

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 16, 10, 0, tzinfo=IST)  # Wednesday inside the session
DAY = date(2026, 12, 15)


class Ledger:
    def __init__(self) -> None:
        self.rows: list[LiveFill] = []

    def fills(self) -> list[LiveFill]:
        return list(self.rows)

    def add(self, fill: LiveFill) -> bool:
        key = (fill.lane, fill.ref, fill.symbol, fill.side)
        if any((r.lane, r.ref, r.symbol, r.side) == key for r in self.rows):
            return False
        self.rows.append(fill)
        return True


class Paper:
    def __init__(self, card: RebalanceCard | None) -> None:
        self.card = card

    def pending_card(self) -> RebalanceCard | None:
        return self.card


class Live:
    def __init__(self, prices: dict[str, str], down: bool = False) -> None:
        self.prices = {k: D(v) for k, v in prices.items()}
        self.down = down
        self.asked: list[str] = []

    def last_prices(self, symbols: Sequence[str]) -> dict[str, D]:
        if self.down:
            raise DataSourceError("upstox down")
        self.asked = list(symbols)
        return {s: p for s, p in self.prices.items() if s in symbols}


def card(*buys: tuple[str, int, str]) -> RebalanceCard:
    return RebalanceCard(DAY, "bullish", (), tuple(CardLine(s, q, D(p)) for s, q, p in buys), ())


def plan(*lines: PlanLine) -> AiPlan:
    return AiPlan(DAY, "bullish", lines, "m", "h")


def buy(symbol: str, weight: float = 0.3, stop: float = 0.15, hold: int = 2) -> PlanLine:
    return PlanLine(symbol, Entry.NEXT_OPEN, weight, stop, hold, "x")


def tick(paper: Paper, swing: Plans, ledger: Ledger, live: Live, now: datetime = NOW):  # type: ignore[no-untyped-def]
    closes = {s: D("100") for s in ("A", "B", "C", "D", "E", "F", "G")}
    return live_tick(now, paper=paper, swing=swing, ledger=ledger, live=live,  # type: ignore[arg-type]
                     last_closes=closes, latest_day=DAY, costs=CostModel())  # fmt: skip


def test_v2_card_buys_fill_at_the_live_price_once() -> None:
    ledger, live = Ledger(), Live({"A": "101", "B": "120"})
    paper = Paper(card(("A", 50, "100"), ("B", 10, "100")))  # B opened 20% over the card: skipped
    first = tick(paper, Plans(), ledger, live)
    assert [(f.symbol, f.price, f.lane) for f in first.fills] == [("A", D("101"), V2_LANE)]
    assert first.fills[0].at.tzinfo is UTC and first.fills[0].quantity <= 50
    assert tick(paper, Plans(), ledger, live).fills == ()  # same card, same stock: no double fill


def test_v2_card_sells_a_held_stock_at_the_live_price() -> None:
    ledger, live = Ledger(), Live({"A": "101"})
    tick(Paper(card(("A", 50, "100"))), Plans(), ledger, live)
    sell_card = RebalanceCard(date(2027, 1, 29), "bullish", (CardLine("A", 50, D("101")),), (), ())
    live2 = Live({"A": "108", "B": "99"})
    out = tick(Paper(sell_card), Plans(), ledger, live2)
    assert [(f.side.value, f.price) for f in out.fills] == [("sell", D("108"))]
    assert open_positions(ledger.fills(), V2_LANE) == {}


def test_swing_plan_fills_with_a_stop_by_formula_and_exits_on_a_stop_hit() -> None:
    ledger, swing = Ledger(), Plans()
    swing.save(plan(buy("A", 0.3, 0.15, 2)))
    bought = tick(Paper(None), swing, ledger, Live({"A": "101"}))
    (f,) = bought.fills
    assert f.lane == SWING_LANE and f.stop_price == D("85.85") and 290 <= f.quantity <= 297
    assert f.target_price == D("131.30") and f.hold_weeks == 2  # 101 + 2 x 15.15 (ADR 0016)
    out = tick(Paper(None), swing, ledger, Live({"A": "85.80"}))
    assert [(x.reason, x.price) for x in out.fills] == [("stop", D("85.80"))]
    again = tick(Paper(None), swing, ledger, Live({"A": "101"}))  # cooldown after a stop
    assert again.fills == ()


def test_swing_caps_open_positions_at_five() -> None:
    ledger, swing = Ledger(), Plans()
    names = ["A", "B", "C", "D", "E", "F", "G"]
    swing.save(plan(*[buy(n, 0.1) for n in names]))
    out = tick(Paper(None), swing, ledger, Live(dict.fromkeys(names, "100.5")))
    assert len(out.fills) == 5


def test_old_plan_is_ignored_and_swing_hold_ends_by_the_calendar() -> None:
    ledger, swing = Ledger(), Plans()
    swing.save(AiPlan(date(2026, 12, 1), "bullish", (buy("A"),), "m", "h"))  # not the latest day
    assert tick(Paper(None), swing, ledger, Live({"A": "100.5"})).note.startswith(
        "nothing to watch"
    )
    swing.save(plan(buy("A", 0.3, 0.15, 2)))
    tick(Paper(None), swing, ledger, Live({"A": "100.5"}))
    early = datetime(2026, 12, 29, 10, 0, tzinfo=IST)  # 13 days on: the 2 weeks are not over
    assert tick(Paper(None), swing, ledger, Live({"A": "103"}), early).fills == ()
    later = datetime(2026, 12, 30, 10, 0, tzinfo=IST)  # a Wednesday, 2 weeks on
    out = tick(Paper(None), swing, ledger, Live({"A": "103"}), later)
    assert [x.reason for x in out.fills] == ["hold"]


def test_swing_sells_at_the_profit_target_at_the_live_price() -> None:
    ledger, swing = Ledger(), Plans()
    swing.save(plan(buy("A", 0.3, 0.15, 3)))
    tick(Paper(None), swing, ledger, Live({"A": "101"}))
    assert tick(Paper(None), swing, ledger, Live({"A": "131.25"})).fills == ()  # just under 131.30
    out = tick(Paper(None), swing, ledger, Live({"A": "131.30"}))
    assert [(x.reason, x.price) for x in out.fills] == [("target", D("131.30"))]


def test_closed_market_holiday_and_source_down_do_nothing() -> None:
    ledger = Ledger()
    paper = Paper(card(("A", 5, "100")))
    assert (
        tick(
            paper, Plans(), ledger, Live({"A": "100"}), datetime(2026, 12, 16, 8, 0, tzinfo=IST)
        ).note
        == "market closed"
    )
    holiday = tick(paper, Plans(), ledger, Live({"A": "100", "B": "100"}))
    assert holiday.fills == () and "looks closed" in holiday.note
    with pytest.raises(DataSourceError):
        tick(paper, Plans(), ledger, Live({"A": "101"}, down=True))
    assert ledger.rows == []


def test_watchlist_has_card_plan_and_held_stocks() -> None:
    ledger = Ledger()
    p = plan(buy("P"))
    assert watchlist(card(("A", 1, "1")), p, ledger) == ["A", "P"]
    assert watchlist(None, None, ledger) == []
