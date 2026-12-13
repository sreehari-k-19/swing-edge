"""Gate 4: event and news filter (spec: strategy engine, Gate 4). Pure.

A signal on day T is blocked if, among events announced by T's close, any results,
board meeting or ex-date falls inside the holding window. The window starts on T
(results after today's close still gap the stock tomorrow) and ends HOLD_MAX weekdays
after T, plus HOLIDAY_SLACK weekdays because future exchange holidays are not known live.

News risk and sentiment come with the AI layer; when unknown (None) they are skipped.
"""

from collections.abc import Iterable
from datetime import date, timedelta
from enum import StrEnum

from swing_edge.domain.market.events import CorporateEvent, EventKind, blocking_events

HOLIDAY_SLACK = 1  # ASSUMPTION (confirmed 2026-12-12): one extra weekday covers a holiday
STRONG_NEGATIVE_SENTIMENT = -0.5  # ASSUMPTION: 5-day average on a -1..+1 scale (AI phase)


class EventReason(StrEnum):
    RESULTS_IN_WINDOW = "results_in_window"
    BOARD_MEETING_IN_WINDOW = "board_meeting_in_window"
    EX_DATE_IN_WINDOW = "ex_date_in_window"
    NEWS_RISK = "news_risk"
    NEGATIVE_SENTIMENT = "negative_sentiment"


_KIND_REASON = {
    EventKind.RESULTS: EventReason.RESULTS_IN_WINDOW,
    EventKind.BOARD_MEETING: EventReason.BOARD_MEETING_IN_WINDOW,
    EventKind.EX_DATE: EventReason.EX_DATE_IN_WINDOW,
}


def holding_window(as_of: date, hold_max_days: int) -> tuple[date, date]:
    """[T, the (hold_max + slack)-th weekday after T]."""
    end, counted = as_of, 0
    while counted < hold_max_days + HOLIDAY_SLACK:
        end += timedelta(days=1)
        counted += end.weekday() < 5  # noqa: PLR2004 - Mon-Fri
    return as_of, end


def event_reasons(
    symbol: str,
    as_of: date,
    hold_max_days: int,
    events: Iterable[CorporateEvent],
    *,
    news_risk_flag: bool | None = None,
    sentiment_5d: float | None = None,
) -> list[EventReason]:
    """Reasons the signal fails Gate 4 (empty = passes), in a stable order."""
    start, end = holding_window(as_of, hold_max_days)
    found = {_KIND_REASON[e.kind] for e in blocking_events(events, symbol, start, end, as_of)}
    reasons = [r for r in _KIND_REASON.values() if r in found]
    if news_risk_flag:
        reasons.append(EventReason.NEWS_RISK)
    if sentiment_5d is not None and sentiment_5d <= STRONG_NEGATIVE_SENTIMENT:
        reasons.append(EventReason.NEGATIVE_SENTIMENT)
    return reasons
