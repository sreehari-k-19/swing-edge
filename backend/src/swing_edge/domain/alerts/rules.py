"""Phase 1.5 alert rules for the v2 momentum portfolio (docs/phase-1-5-basic-alerts.md). Pure.

Each rule turns end-of-day facts into zero or more `Alert`s. Rules never add trading rules:
they read the strategy's own outputs (cards, ranks, regime) and report them.
"""

from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import IntEnum, StrEnum

from swing_edge.domain.market.events import CorporateEvent, blocking_events
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard

GAP_LIMIT = Decimal("0.05")  # a buy opening > 5% above its card reference
CRASH_LIMIT = -0.10  # a holding closing > 10% down in a day
BUFFER_MARGIN = 5  # alerts plan: warn when a holding is within 5 ranks of the exit (25 of 30)
EVENT_WINDOW_DAYS = 5  # trading days ahead
DRAWDOWN_LEVELS = (0.10, 0.15, 0.20)  # spec: 10% aware, 15% pause; user 2026-12-15: 20% stop
SUPPRESS_DAYS = 5  # weekdays before the same alert may repeat (unless worse)


class AlertKind(StrEnum):
    ORDER_REMINDER = "order_reminder"
    GAP_WARNING = "gap_warning"
    REGIME_CHANGE = "regime_change"
    HOLDING_CRASH = "holding_crash"
    BUFFER_WATCH = "buffer_watch"
    EVENT_AHEAD = "event_ahead"
    DRAWDOWN = "drawdown"


class Urgency(IntEnum):
    INFO = 1
    IMPORTANT = 2
    URGENT = 3  # sent as its own message


@dataclass(frozen=True, slots=True)
class Alert:
    kind: AlertKind
    day: date
    symbol: str | None
    urgency: Urgency
    text: str
    level: int = 1  # higher = worse; a worse level is sent again inside the window

    @property
    def key(self) -> tuple[str, str | None]:
        return (self.kind.value, self.symbol)


def gap_warnings(
    day: date, buys: Sequence[CardLine], opens: Mapping[str, Decimal], *, live: bool = False
) -> list[Alert]:
    """Buys priced more than 5% above the card's reference price.

    `opens` are today's opens (evening check) or live prices (`live=True`, 9:20 entry check).
    """
    verb = "is trading" if live else "opened"
    out = []
    for line in buys:
        price = opens.get(line.symbol)
        if price is None or line.ref_price <= 0:
            continue
        gap = price / line.ref_price - 1
        if gap > GAP_LIMIT:
            move = f"{line.ref_price} -> {price}"
            text = f"{line.symbol} {verb} {gap:.1%} above the card price ({move})."
            out.append(Alert(AlertKind.GAP_WARNING, day, line.symbol, Urgency.INFO, text))
    return out


def regime_change(day: date, before: str | None, now: str | None) -> list[Alert]:
    if before is None or now is None or before == now:
        return []
    note = " The next card buys nothing new while it stays weak." if now == "bearish" else ""
    text = f"Market regime changed: {before} -> {now}.{note}"
    return [Alert(AlertKind.REGIME_CHANGE, day, None, Urgency.INFO, text)]


def holding_crashes(
    day: date,
    holdings: Set[str],
    prev_close: Mapping[str, float],
    close: Mapping[str, float],
    flagged: Mapping[str, str],
) -> list[Alert]:
    """Holdings down > 10% today, or put on the F&O ban / ASM / GSM list (`flagged`: reason)."""
    out = []
    for s in sorted(holdings):
        before, now = prev_close.get(s), close.get(s)
        if before and now and now / before - 1 <= CRASH_LIMIT:
            text = (
                f"{s} fell {now / before - 1:.1%} today. Check the news; the rules still say hold."
            )
            out.append(Alert(AlertKind.HOLDING_CRASH, day, s, Urgency.URGENT, text))
        elif s in flagged:
            text = f"{s} is now on the {flagged[s]} list. Check the news; the rules still say hold."
            out.append(Alert(AlertKind.HOLDING_CRASH, day, s, Urgency.URGENT, text))
    return out


def buffer_watch(
    day: date, holdings: Set[str], ranks: Mapping[str, int], exit_rank: int
) -> list[Alert]:
    """Holdings ranked within 5 of `exit_rank` or worse (sold beyond it at month-end)."""
    watch_from = exit_rank - BUFFER_MARGIN
    out = []
    for s in sorted(holdings):
        rank = ranks.get(s)
        if rank is not None and rank > watch_from:
            text = f"{s} is ranked {rank} (it is sold below {exit_rank} at month-end)."
            out.append(Alert(AlertKind.BUFFER_WATCH, day, s, Urgency.INFO, text))
    return out


def events_ahead(day: date, holdings: Set[str], events: Iterable[CorporateEvent]) -> list[Alert]:
    """Results, board meetings or ex-dates of holdings in the next 5 trading days."""
    end, counted = day, 0
    while counted < EVENT_WINDOW_DAYS:
        end += timedelta(days=1)
        counted += end.weekday() < 5  # noqa: PLR2004 - Mon-Fri
    pool = list(events)
    out = []
    for s in sorted(holdings):
        for e in blocking_events(pool, s, day + timedelta(days=1), end, as_of=day):
            text = f"{s}: {e.kind.value.replace('_', ' ')} on {e.event_date}."
            out.append(Alert(AlertKind.EVENT_AHEAD, day, s, Urgency.INFO, text))
    return out


def drawdown_alert(day: date, curve: Mapping[date, Decimal]) -> list[Alert]:
    """Equity 10% / 15% below its peak (level 1 / 2)."""
    if not curve:
        return []
    values = [float(v) for _, v in sorted(curve.items())]
    peak, now = max(values), values[-1]
    drawdown = 1 - now / peak if peak else 0.0
    level = sum(drawdown >= lvl for lvl in DRAWDOWN_LEVELS)
    if level == 0:
        return []
    if level == len(DRAWDOWN_LEVELS):
        text = (
            f"Paper equity is {drawdown:.1%} below its peak. Paper-trading rule: stop and "
            "review before any new buy (you decide)."
        )
        return [Alert(AlertKind.DRAWDOWN, day, None, Urgency.URGENT, text, level)]
    if level == len(DRAWDOWN_LEVELS) - 1:
        text = (
            f"Paper equity is {drawdown:.1%} below its peak. Spec: pause and review (you decide)."
        )
        return [Alert(AlertKind.DRAWDOWN, day, None, Urgency.URGENT, text, level)]
    text = f"Paper equity is {drawdown:.1%} below its peak."
    return [Alert(AlertKind.DRAWDOWN, day, None, Urgency.IMPORTANT, text, level)]


def order_reminder(card: RebalanceCard) -> str:
    """Morning message for the fill day."""
    lines = [f"Orders today (card {card.as_of}), place at or near the open:"]
    lines += [f"SELL {c.symbol} x{c.quantity}" for c in card.sells]
    lines += [f"BUY  {c.symbol} x{c.quantity} (ref {c.ref_price})" for c in card.buys]
    if not card.sells and not card.buys:
        lines.append("Nothing to trade this month.")
    lines.append("Paper trading only. Log real fills with `swing-edge journal add`.")
    return "\n".join(lines)


def suppress(
    alerts: Iterable[Alert], sent: Mapping[tuple[str, str | None], tuple[date, int]], day: date
) -> list[Alert]:
    """Drop alerts already sent within the window, unless this one is worse (higher level)."""
    out = []
    for a in alerts:
        last = sent.get(a.key)
        if last is None or a.level > last[1] or _weekdays_between(last[0], day) >= SUPPRESS_DAYS:
            out.append(a)
    return out


def digest(day: date, alerts: Sequence[Alert]) -> str:
    """One evening message, most important first."""
    if not alerts:
        return f"Alerts {day}: none."
    ordered = sorted(alerts, key=lambda a: (-a.urgency, a.kind.value, a.symbol or ""))
    marks = {Urgency.URGENT: "!!", Urgency.IMPORTANT: "! ", Urgency.INFO: "- "}
    lines = [f"Alerts {day}:"] + [f"{marks[a.urgency]} {a.text}" for a in ordered]
    lines.append("Paper trading only.")
    return "\n".join(lines)


def _weekdays_between(start: date, end: date) -> int:
    count, d = 0, start
    while d < end:
        d += timedelta(days=1)
        count += d.weekday() < 5  # noqa: PLR2004
    return count
