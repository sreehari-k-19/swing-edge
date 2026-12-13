from datetime import date

import pytest

from swing_edge.domain.market.events import CorporateEvent, EventKind
from swing_edge.domain.signals.event_filter import EventReason as R
from swing_edge.domain.signals.event_filter import event_reasons, holding_window

FRI = date(2024, 7, 5)


def ev(day: date, kind: EventKind, known: date, symbol: str = "ABC") -> CorporateEvent:
    return CorporateEvent(symbol, day, kind, known)


def test_window_counts_weekdays_plus_slack() -> None:
    # 10 weekdays + 1 slack after Fri 5 Jul = Mon 22 Jul
    assert holding_window(FRI, 10) == (FRI, date(2024, 7, 22))
    assert holding_window(FRI, 0) == (FRI, date(2024, 7, 8))


def test_blocks_known_events_in_window() -> None:
    events = [
        ev(date(2024, 7, 19), EventKind.RESULTS, date(2024, 7, 1)),
        ev(date(2024, 7, 10), EventKind.EX_DATE, date(2024, 7, 3)),
        ev(date(2024, 7, 5), EventKind.BOARD_MEETING, date(2024, 6, 28)),  # today counts
        ev(date(2024, 7, 19), EventKind.RESULTS, date(2024, 7, 1), symbol="XYZ"),
    ]
    assert event_reasons("ABC", FRI, 10, events) == [
        R.RESULTS_IN_WINDOW,
        R.BOARD_MEETING_IN_WINDOW,
        R.EX_DATE_IN_WINDOW,
    ]


def test_unannounced_or_outside_window_passes() -> None:
    events = [
        ev(date(2024, 7, 19), EventKind.RESULTS, date(2024, 7, 8)),  # announced after T
        ev(date(2024, 7, 23), EventKind.RESULTS, date(2024, 7, 1)),  # after the window
        ev(date(2024, 7, 4), EventKind.EX_DATE, date(2024, 6, 27)),  # before T
    ]
    assert event_reasons("ABC", FRI, 10, events) == []


@pytest.mark.parametrize(
    ("flag", "sentiment", "expected"),
    [
        (None, None, []),
        (False, -0.4, []),
        (True, None, [R.NEWS_RISK]),
        (None, -0.5, [R.NEGATIVE_SENTIMENT]),
        (True, -0.9, [R.NEWS_RISK, R.NEGATIVE_SENTIMENT]),
    ],
)
def test_news_and_sentiment(flag: bool | None, sentiment: float | None, expected: list[R]) -> None:
    assert (
        event_reasons("ABC", FRI, 10, [], news_risk_flag=flag, sentiment_5d=sentiment) == expected
    )
