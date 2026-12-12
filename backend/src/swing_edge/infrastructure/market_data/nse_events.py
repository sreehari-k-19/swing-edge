"""Corporate events from NSE: board meetings (with announcement time) and ex-dates.

Board meetings: public JSON endpoint, one request per year. The announcement
timestamp (`bm_timestamp`) is the point-in-time `known_from`.

Ex-dates: from the corporate-actions JSON, which has no announcement date. SEBI
requires at least 7 working days' notice of a record date, so ex-date minus 7
calendar days is always on or after the real announcement: no look-ahead.
"""

import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from swing_edge.core.clock import Clock
from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.core.log import get_logger
from swing_edge.domain.market.events import CorporateEvent, EventKind
from swing_edge.infrastructure.market_data.archive_file import YearlyJson
from swing_edge.infrastructure.market_data.http import FileFetcher
from swing_edge.infrastructure.market_data.raw_cache import RawCache

KIND = "nse_board_meetings"
EX_DATE_NOTICE = timedelta(days=7)
_API = "https://www.nseindia.in/api/corporate-board-meetings"
_RESULTS = re.compile(r"financial\s+result", re.IGNORECASE)
# Actions that change what a holder receives on the ex-date (not AGMs or debt interest).
_EX_DATE_SUBJECT = re.compile(
    r"dividend|bonus|split|sub-?division|rights|consolidat|buy\s?back|distribution|reduction",
    re.IGNORECASE,
)
_MAX_DETAIL = 200

log = get_logger(__name__)


def board_meetings_url(year: int) -> str:
    return f"{_API}?index=equities&from_date=01-01-{year}&to_date=31-12-{year}"


def _rows(raw: bytes, what: str) -> list[dict[str, Any]]:
    try:
        rows = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DataSourceError(f"{what}: not JSON") from exc
    if not isinstance(rows, list):
        raise DataSourceError(f"{what}: expected a JSON list")
    return [r for r in rows if isinstance(r, dict)]


def _nse_date(text: object) -> date:
    return datetime.strptime(str(text).strip()[:11], "%d-%b-%Y").date()  # noqa: DTZ007


def parse_board_meetings(raw: bytes) -> list[CorporateEvent]:
    """One event per (symbol, date, kind); `known_from` = earliest announcement."""
    merged: dict[tuple[str, date, EventKind], CorporateEvent] = {}
    for row in _rows(raw, "board meetings"):
        try:
            symbol = str(row["bm_symbol"]).strip()
            meeting = _nse_date(row["bm_date"])
            announced = min(_nse_date(row["bm_timestamp"]), meeting)
        except (KeyError, ValueError):
            continue
        text = f"{row.get('bm_purpose', '')} {row.get('bm_desc', '')}"
        kind = EventKind.RESULTS if _RESULTS.search(text) else EventKind.BOARD_MEETING
        event = _event(symbol, meeting, kind, announced, str(row.get("bm_purpose", "")))
        if event is None:
            continue
        key = (symbol, meeting, kind)
        current = merged.get(key)
        if current is None or event.known_from < current.known_from:
            merged[key] = event
    return sorted(merged.values(), key=_order)


def parse_ex_dates(raw: bytes) -> list[CorporateEvent]:
    """EQ-series dividends, bonuses, splits, rights etc. as ex-date events."""
    merged: dict[tuple[str, date], CorporateEvent] = {}
    for row in _rows(raw, "corporate actions"):
        subject = str(row.get("subject", ""))
        if str(row.get("series", "")).strip() != "EQ" or not _EX_DATE_SUBJECT.search(subject):
            continue
        try:
            ex_date = _nse_date(row["exDate"])
        except (KeyError, ValueError):
            continue
        symbol = str(row.get("symbol", "")).strip()
        event = _event(symbol, ex_date, EventKind.EX_DATE, ex_date - EX_DATE_NOTICE, subject)
        if event is not None and (symbol, ex_date) not in merged:
            merged[(symbol, ex_date)] = event
    return sorted(merged.values(), key=_order)


def _event(
    symbol: str, day: date, kind: EventKind, known_from: date, detail: str
) -> CorporateEvent | None:
    try:
        return CorporateEvent(symbol, day, kind, known_from, detail[:_MAX_DETAIL])
    except InvalidModelError:
        return None


def _order(e: CorporateEvent) -> tuple[str, date, str]:
    return (e.symbol, e.event_date, e.kind.value)


class NseEventSource:
    """`EventSource`: board meetings plus ex-dates, per year."""

    def __init__(
        self,
        fetcher: FileFetcher,
        cache: RawCache,
        clock: Clock,
        corp_actions_raw: Callable[[int], bytes],
    ) -> None:
        self._meetings = YearlyJson(fetcher, cache, clock, kind=KIND, url_for=board_meetings_url)
        self._corp_actions_raw = corp_actions_raw

    def events_for_year(self, year: int) -> list[CorporateEvent]:
        events = parse_board_meetings(self._meetings.raw(year))
        events += parse_ex_dates(self._corp_actions_raw(year))
        return sorted(events, key=_order)
