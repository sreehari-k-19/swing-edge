from datetime import date, timedelta
from decimal import Decimal as D

from swing_edge.domain.alerts.rules import (
    Alert,
    AlertKind,
    Urgency,
    buffer_watch,
    digest,
    drawdown_alert,
    events_ahead,
    gap_warnings,
    holding_crashes,
    order_reminder,
    regime_change,
    suppress,
)
from swing_edge.domain.market.events import CorporateEvent, EventKind
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard

FRI = date(2026, 12, 11)


def test_gap_warning_only_above_5_percent() -> None:
    buys = [CardLine("A", 10, D(100)), CardLine("B", 10, D(100)), CardLine("C", 10, D(100))]
    alerts = gap_warnings(FRI, buys, {"A": D("105.5"), "B": D("104.9")})  # C has no open
    assert [a.symbol for a in alerts] == ["A"] and "5.5%" in alerts[0].text


def test_live_gap_warning_uses_same_limit_with_live_wording() -> None:
    buys = [CardLine("A", 10, D(100)), CardLine("B", 10, D(100))]
    alerts = gap_warnings(FRI, buys, {"A": D("106"), "B": D("105")}, live=True)
    assert [a.symbol for a in alerts] == ["A"]
    assert "is trading 6.0% above" in alerts[0].text and "opened" not in alerts[0].text


def test_regime_change() -> None:
    assert regime_change(FRI, "bullish", "bullish") == []
    assert regime_change(FRI, None, "bullish") == []
    [a] = regime_change(FRI, "bullish", "bearish")
    assert "buys nothing new" in a.text and a.urgency is Urgency.INFO
    assert "buys nothing" not in regime_change(FRI, "bearish", "neutral")[0].text


def test_holding_crash_and_flags() -> None:
    alerts = holding_crashes(
        FRI,
        {"A", "B", "C", "D"},
        prev_close={"A": 100.0, "B": 100.0, "C": 100.0},
        close={"A": 89.0, "B": 91.0, "C": 100.0},
        flagged={"C": "GSM", "D": "F&O ban"},
    )
    assert [(a.symbol, a.urgency) for a in alerts] == [
        ("A", Urgency.URGENT),
        ("C", Urgency.URGENT),
        ("D", Urgency.URGENT),
    ]
    assert "-11.0%" in alerts[0].text and "GSM" in alerts[1].text


def test_buffer_watch() -> None:
    alerts = buffer_watch(FRI, {"A", "B", "C"}, {"A": 10, "B": 26, "C": 31}, exit_rank=30)
    assert [a.symbol for a in alerts] == ["B", "C"]


def test_events_ahead_known_and_within_5_trading_days() -> None:
    events = [
        CorporateEvent("A", date(2026, 12, 17), EventKind.RESULTS, date(2026, 12, 1)),  # Thu: day 4
        CorporateEvent("A", date(2026, 12, 21), EventKind.EX_DATE, date(2026, 12, 1)),  # Mon: day 6
        CorporateEvent(
            "B", date(2026, 12, 14), EventKind.RESULTS, date(2026, 12, 12)
        ),  # announced later
        CorporateEvent("X", date(2026, 12, 14), EventKind.RESULTS, date(2026, 12, 1)),  # not held
    ]
    alerts = events_ahead(FRI, {"A", "B"}, events)
    assert [(a.symbol, "results" in a.text) for a in alerts] == [("A", True)]


def test_drawdown_levels() -> None:
    def curve(*values: int) -> dict[date, D]:
        return {FRI + timedelta(days=i): D(v) for i, v in enumerate(values)}

    assert drawdown_alert(FRI, {}) == []
    assert drawdown_alert(FRI, curve(100, 95)) == []
    [ten] = drawdown_alert(FRI, curve(100, 89))
    assert (ten.level, ten.urgency) == (1, Urgency.IMPORTANT)
    [fifteen] = drawdown_alert(FRI, curve(100, 120, 100))
    assert (fifteen.level, fifteen.urgency) == (
        2,
        Urgency.URGENT,
    ) and "pause and review" in fifteen.text
    [twenty] = drawdown_alert(FRI, curve(100, 79))
    assert (twenty.level, twenty.urgency) == (3, Urgency.URGENT) and "stop" in twenty.text


def test_suppress_repeats_but_not_worse_or_old() -> None:
    a = Alert(AlertKind.DRAWDOWN, FRI, None, Urgency.IMPORTANT, "x", level=1)
    worse = Alert(AlertKind.DRAWDOWN, FRI, None, Urgency.URGENT, "y", level=2)
    sent = {a.key: (FRI - timedelta(days=2), 1)}
    assert suppress([a], sent, FRI) == []
    assert suppress([worse], sent, FRI) == [worse]
    assert suppress([a], {a.key: (FRI - timedelta(days=8), 1)}, FRI) == [a]  # 6 weekdays ago
    assert suppress([a], {}, FRI) == [a]


def test_digest_and_reminder() -> None:
    assert digest(FRI, []) == f"Alerts {FRI}: none."
    info = Alert(AlertKind.BUFFER_WATCH, FRI, "B", Urgency.INFO, "B slipped")
    urgent = Alert(AlertKind.HOLDING_CRASH, FRI, "A", Urgency.URGENT, "A crashed")
    lines = digest(FRI, [info, urgent]).splitlines()
    assert lines[1].startswith("!! A crashed") and lines[2].startswith("- ")
    card = RebalanceCard(FRI, "bullish", (CardLine("S", 5, D(10)),), (CardLine("B", 3, D(20)),), ())
    text = order_reminder(card)
    assert "SELL S x5" in text and "BUY  B x3" in text
    assert "Nothing to trade" in order_reminder(RebalanceCard(FRI, None, (), (), ()))
