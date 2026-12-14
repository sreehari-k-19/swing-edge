import itertools
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal as D

from swing_edge.application.ports.repositories import PaperPosition
from swing_edge.application.use_cases.alerts import (
    AlertStores,
    entry_check,
    evening_alerts,
    morning_reminder,
)
from swing_edge.application.use_cases.paper import fill_card, make_card, mark_equity
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.alerts.rules import AlertKind, Urgency
from swing_edge.domain.market.events import CorporateEvent, EventKind
from swing_edge.domain.market.models import Candle
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.domain.risk.costs import CostModel
from tests.fakes import MemoryAlertLog, MemoryBans, MemoryEvents, MemorySurveillance
from tests.unit.application.test_paper import DAYS, P, Paper, stores

LAST = DAYS[-1]


def alert_stores(
    paper: Paper,
    *,
    bans: dict[date, set[str]] | None = None,
    events: list[object] | None = None,
    surveillance: dict[date, set[str]] | None = None,
) -> tuple[AlertStores, MemoryAlertLog]:
    prices, universe, indices = stores()
    log = MemoryAlertLog()
    return (
        AlertStores(
            prices=prices,
            indices=indices,
            universe=universe,
            events=MemoryEvents(events),  # type: ignore[arg-type]
            bans=MemoryBans(bans),
            surveillance=MemorySurveillance(surveillance),
            paper=paper,
            log=log,
        ),
        log,
    )


def hold(paper: Paper, *symbols: str) -> None:
    paper.save_state(D(1000), [PaperPosition(s, 10, DAYS[0], D(100)) for s in symbols])


def test_quiet_day_sends_nothing() -> None:
    paper = Paper()
    hold(paper, "UP")
    st, log = alert_stores(paper)
    result = evening_alerts(LAST, st, P)
    assert result.sent == ()
    assert log.sent == []


def test_ban_is_urgent_and_not_repeated_next_day() -> None:
    paper = Paper()
    hold(paper, "UP", "MID")
    st, log = alert_stores(paper, bans={LAST: {"UP"}}, surveillance={DAYS[0]: {"MID"}})
    first = evening_alerts(LAST, st, P)
    kinds = {(a.kind, a.symbol) for a in first.sent}
    assert kinds == {(AlertKind.HOLDING_CRASH, "UP"), (AlertKind.HOLDING_CRASH, "MID")}
    assert len(first.urgent) == 2
    assert "F&O ban" in first.digest and "surveillance" in first.digest
    assert len(log.sent) == 2
    again = evening_alerts(LAST, st, P)  # same facts the same day: suppressed
    assert again.sent == ()


def test_crash_on_price_drop() -> None:
    paper = Paper()
    hold(paper, "FLAT")
    st, _ = alert_stores(paper)
    st.prices.upsert_candles([Candle("FLAT", LAST, 100, 100, 85, 85, 1000)])  # type: ignore[attr-defined]
    result = evening_alerts(LAST, st, P)
    assert [a.symbol for a in result.sent] == ["FLAT"]
    assert result.sent[0].urgency is Urgency.URGENT


def test_gap_warning_only_on_fill_day() -> None:
    paper = Paper()
    prev = DAYS[-2]
    card = RebalanceCard(prev, "bullish", (), (CardLine("FLAT", 5, D(90)),), ())
    paper.save_card(card)
    paper.mark_filled(prev, LAST)
    st, _ = alert_stores(paper)
    result = evening_alerts(LAST, st, P)  # FLAT opens at 100, card said 90
    assert [a.kind for a in result.sent] == [AlertKind.GAP_WARNING]
    later = evening_alerts(LAST + timedelta(days=1), st, P)  # no bar that day: not the fill day
    assert all(a.kind is not AlertKind.GAP_WARNING for a in later.sent)


def test_event_ahead_and_drawdown() -> None:
    paper = Paper()
    hold(paper, "UP")
    paper.record_equity(DAYS[-3], D(100_000), D(0))
    paper.record_equity(LAST, D(84_000), D(0))
    event = CorporateEvent("UP", LAST + timedelta(days=2), EventKind.RESULTS, LAST)
    st, _ = alert_stores(paper, events=[event])
    result = evening_alerts(LAST, st, P)
    by_kind = {a.kind: a for a in result.sent}
    assert by_kind[AlertKind.EVENT_AHEAD].symbol == "UP"
    assert by_kind[AlertKind.DRAWDOWN].urgency is Urgency.URGENT
    assert any("pause and review" in t for t in result.urgent)


def test_buffer_watch_runs_on_friday_only() -> None:
    friday = max(d for d in DAYS if d.weekday() == 4)
    paper = Paper()
    hold(paper, "FLAT")  # slowest of three: rank 3, exit rank 3, so inside the watch zone
    st, _ = alert_stores(paper)
    on_friday = evening_alerts(friday, st, P)
    assert [(a.kind, a.symbol) for a in on_friday.sent] == [(AlertKind.BUFFER_WATCH, "FLAT")]
    thursday = friday - timedelta(days=1)
    st2, _ = alert_stores(paper)
    assert evening_alerts(thursday, st2, P).sent == ()


def test_morning_reminder() -> None:
    paper = Paper()
    assert morning_reminder(LAST, paper) is None
    card = RebalanceCard(DAYS[-2], "bullish", (), (CardLine("UP", 5, D(100)),), ())
    paper.save_card(card)
    text = morning_reminder(LAST, paper)
    assert text is not None and "UP" in text
    assert morning_reminder(DAYS[-2], paper) is None  # the card day itself: too early


def test_simulated_month_no_duplicates() -> None:
    """Card, morning reminder, fill, then a month of evenings with a two-week F&O ban."""
    paper = Paper()
    banned = {d: {"UP"} for d in DAYS[-30:-15]}
    st, log = alert_stores(paper, bans=banned)
    costs = CostModel()
    card_day = DAYS[-40]
    make_card(
        card_day,
        prices=st.prices,
        universe=st.universe,
        indices=st.indices,
        paper=paper,
        params=P,
        costs=costs,
    )
    fill_day = DAYS[-39]
    assert morning_reminder(fill_day, paper) is not None
    assert fill_card(fill_day, prices=st.prices, paper=paper, costs=costs) is not None
    assert morning_reminder(fill_day + timedelta(days=1), paper) is None  # filled: quiet
    seen: list[tuple[date, str, str | None]] = []
    for day in DAYS[-39:-9]:
        mark_equity(paper, st.prices)
        result = evening_alerts(day, st, P)
        seen += [(a.day, a.kind.value, a.symbol) for a in result.sent]
    assert len(seen) == len(set(seen))
    by_key: dict[tuple[str, str | None], list[date]] = {}
    for d, kind, sym in seen:
        by_key.setdefault((kind, sym), []).append(d)
    for days in by_key.values():  # a repeat needs 5 weekdays in between
        for a, b in itertools.pairwise(days):
            assert (
                sum(1 for i in range(1, (b - a).days + 1) if (a + timedelta(i)).weekday() < 5) >= 5
            )
    assert len(log.sent) == len(seen)
    ban_days = by_key[("holding_crash", "UP")]
    assert len(ban_days) >= 2  # long ban: reminded again after 5 weekdays, not daily
    assert len(ban_days) < len(banned)


class FakeLive:
    def __init__(self, prices: dict[str, D] | None = None, *, fail: bool = False) -> None:
        self.prices = prices or {}
        self.fail = fail
        self.asked: list[str] = []

    def last_prices(self, symbols: Sequence[str]) -> dict[str, D]:
        self.asked += list(symbols)
        if self.fail:
            raise DataSourceError("upstox down")
        return {s: p for s, p in self.prices.items() if s in symbols}


def _pending(paper: Paper) -> None:
    buys = (CardLine("UP", 5, D(100)), CardLine("FLAT", 5, D(200)), CardLine("GONE", 5, D(50)))
    paper.save_card(RebalanceCard(DAYS[-2], "bullish", (), buys, ()))


def test_entry_check_quiet_without_pending_card() -> None:
    live = FakeLive()
    assert entry_check(LAST, Paper(), live) is None
    assert live.asked == []  # no card: no Upstox call


def test_entry_check_warns_on_gaps_above_5_percent() -> None:
    paper = Paper()
    _pending(paper)
    live = FakeLive({"UP": D("106"), "FLAT": D("201")})
    result = entry_check(LAST, paper, live)
    assert result is not None
    assert [a.symbol for a in result.alerts] == ["UP"]
    assert result.missing == ("GONE",)
    assert "UP is trading 6.0% above" in result.text and "GONE" in result.text
    assert sorted(live.asked) == ["FLAT", "GONE", "UP"]


def test_entry_check_all_clear_and_not_on_card_day() -> None:
    paper = Paper()
    _pending(paper)
    result = entry_check(LAST, paper, FakeLive({"UP": D(100), "FLAT": D(200), "GONE": D(50)}))
    assert result is not None and result.alerts == () and "No buy gapped" in result.text
    assert entry_check(DAYS[-2], paper, FakeLive()) is None  # card day itself: too early


def test_entry_check_source_down_says_so() -> None:
    paper = Paper()
    _pending(paper)
    result = entry_check(LAST, paper, FakeLive(fail=True))
    assert result is not None and result.failed
    assert "check prices in the broker app" in result.text
