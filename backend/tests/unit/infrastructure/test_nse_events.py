import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from swing_edge.core.clock import FixedClock
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.events import EventKind
from swing_edge.infrastructure.market_data.nse_events import (
    NseEventSource,
    board_meetings_url,
    parse_board_meetings,
    parse_ex_dates,
)
from swing_edge.infrastructure.market_data.raw_cache import RawCache


def bm(symbol: str, day: str, stamp: str, purpose: str, desc: str = "") -> dict[str, str]:
    return {
        "bm_symbol": symbol,
        "bm_date": day,
        "bm_timestamp": stamp,
        "bm_purpose": purpose,
        "bm_desc": desc,
    }


MEETINGS = json.dumps(
    [
        bm("RELIANCE", "19-Jul-2024", "11-Jul-2024 18:00:01", "Financial Results"),
        bm(
            "RELIANCE",
            "19-Jul-2024",
            "09-Jul-2024 17:00:00",
            "RELIANCE has informed ...",
            "to consider the Unaudited Financial results",
        ),
        bm("RELIANCE", "05-Sep-2024", "29-Aug-2024 10:00:00", "Bonus"),
        bm(
            "LATE", "05-Sep-2024", "06-Sep-2024 10:00:00", "Fund Raising"
        ),  # stamped after the meeting
        bm("bad", "05-Sep-2024", "29-Aug-2024 10:00:00", "Bonus"),
        {"bm_symbol": "NODATE"},
    ]
).encode()

ACTIONS = json.dumps(
    [
        {"symbol": "RELIANCE", "series": "EQ", "exDate": "28-Oct-2024", "subject": "Bonus 1:1"},
        {
            "symbol": "RELIANCE",
            "series": "EQ",
            "exDate": "28-Oct-2024",
            "subject": "Dividend - Rs 5",
        },
        {
            "symbol": "ABC",
            "series": "EQ",
            "exDate": "02-Jan-2024",
            "subject": "Annual General Meeting",
        },
        {"symbol": "GSEC", "series": "GS", "exDate": "02-Jan-2024", "subject": "Interest Payment"},
        {"symbol": "XYZ", "series": "EQ", "exDate": "bad", "subject": "Dividend"},
    ]
).encode()


def test_board_meetings_merge_and_point_in_time() -> None:
    events = {(e.symbol, e.kind): e for e in parse_board_meetings(MEETINGS)}
    results = events[("RELIANCE", EventKind.RESULTS)]
    assert results.event_date == date(2024, 7, 19)
    assert results.known_from == date(2024, 7, 9)  # earliest announcement wins
    assert events[("RELIANCE", EventKind.BOARD_MEETING)].known_from == date(2024, 8, 29)
    assert events[("LATE", EventKind.BOARD_MEETING)].known_from == date(2024, 9, 5)  # capped
    assert len(events) == 3


def test_ex_dates_eq_holder_actions_only() -> None:
    [event] = parse_ex_dates(ACTIONS)
    assert (event.symbol, event.event_date, event.known_from) == (
        "RELIANCE",
        date(2024, 10, 28),
        date(2024, 10, 21),
    )
    assert event.detail == "Bonus 1:1"


@pytest.mark.parametrize("raw", [b"<html>", b"{}"])
def test_bad_json(raw: bytes) -> None:
    with pytest.raises(DataSourceError):
        parse_board_meetings(raw)


class Fetcher:
    def get(self, url: str) -> bytes | None:
        return MEETINGS if url == board_meetings_url(2024) else None


def test_source_combines_both(tmp_path: Path) -> None:
    clock = FixedClock(datetime(2026, 12, 12, tzinfo=UTC))
    source = NseEventSource(Fetcher(), RawCache(tmp_path), clock, lambda _year: ACTIONS)
    kinds = sorted(e.kind for e in source.events_for_year(2024))
    assert kinds.count(EventKind.EX_DATE) == 1
    assert kinds.count(EventKind.RESULTS) == 1
    with pytest.raises(DataSourceError, match="2023"):
        source.events_for_year(2023)
