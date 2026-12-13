"""NSE corporate announcements (company filings) as news items.

Public JSON endpoint, no cookies. One request per window of days; responses are
cached gzip-compressed. Windows that ended more than 2 days ago never change and
are cached forever; recent windows are fetched at most once a day.
"""

import gzip
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

from swing_edge.core.clock import IST, Clock, market_date
from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.core.log import get_logger
from swing_edge.domain.market.news import NewsItem
from swing_edge.infrastructure.market_data.http import FileFetcher
from swing_edge.infrastructure.market_data.raw_cache import RawCache

KIND = "nse_announcements"
SOURCE = "nse"
_API = "https://www.nseindia.in/api/corporate-announcements"
SETTLED_AFTER = timedelta(days=2)  # late filings for a day stop arriving within 2 days
MAX_TEXT = 600  # filings can be pages long; the first lines carry the news

log = get_logger(__name__)


def announcements_url(start: date, end: date) -> str:
    return f"{_API}?index=equities&from_date={start:%d-%m-%Y}&to_date={end:%d-%m-%Y}"


def parse_announcements(raw: bytes) -> list[NewsItem]:
    """News items from one response; bad rows are skipped, duplicates dropped."""
    try:
        rows = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DataSourceError("announcements: not JSON") from exc
    if not isinstance(rows, list):
        raise DataSourceError("announcements: expected a JSON list")
    items: dict[str, NewsItem] = {}
    skipped = 0
    for row in rows:
        item = _item(row) if isinstance(row, dict) else None
        if item is None:
            skipped += 1
        else:
            items.setdefault(item.uid, item)
    if skipped:
        log.warning("announcement_rows_skipped", count=skipped)
    return sorted(items.values(), key=lambda i: (i.published_at, i.uid))


def _item(row: dict[str, Any]) -> NewsItem | None:
    try:
        published = datetime.strptime(str(row["an_dt"]).strip(), "%d-%b-%Y %H:%M:%S")  # noqa: DTZ007
        category = str(row.get("desc") or "").strip()
        name = str(row.get("sm_name") or row["symbol"]).strip()
        return NewsItem(
            uid=f"{SOURCE}:{row['seq_id']}",
            symbol=str(row["symbol"]).strip(),
            published_at=published.replace(tzinfo=IST).astimezone(UTC),
            source=SOURCE,
            category=category,
            title=f"{name}: {category}",
            text=str(row.get("attchmntText") or "").strip()[:MAX_TEXT],
            url=row.get("attchmntFile") or None,
        )
    except (KeyError, ValueError, InvalidModelError):
        return None


class NseAnnouncementSource:
    """`NewsSource` over the NSE announcements endpoint, with a polite cache."""

    def __init__(
        self,
        fetcher: FileFetcher,
        cache: RawCache,
        clock: Clock,
        refresh_after: timedelta | None = None,
    ) -> None:
        """`refresh_after`: refetch a window reaching today once its copy is this old.

        None (the evening job) = at most once a day; on-demand commands pass 15 minutes.
        """
        self._fetcher = fetcher
        self._cache = cache
        self._clock = clock
        self._refresh_after = refresh_after

    def window(self, start: date, end: date) -> list[NewsItem]:
        """All filings announced from `start` to `end` (inclusive)."""
        return parse_announcements(self._raw(start, end))

    def _raw(self, start: date, end: date) -> bytes:
        today = market_date(self._clock.now())
        settled = end < today - SETTLED_AFTER
        suffix = f".to{end:%Y%m%d}" + ("" if settled else f".asof{today:%Y%m%d}") + ".json.gz"
        cached = self._cache.read(KIND, start, suffix)
        if cached is not None and not self._stale(start, end, suffix, today):
            return gzip.decompress(cached)
        data = self._fetcher.get(announcements_url(start, end))
        if data is None:
            raise DataSourceError(f"announcements {start}..{end}: not found")
        parse_announcements(data)  # validate before caching: never cache a broken file
        self._cache.write(KIND, start, suffix, gzip.compress(data))
        return data

    def _stale(self, start: date, end: date, suffix: str, today: date) -> bool:
        """A copy of a window reaching today, older than `refresh_after`."""
        if self._refresh_after is None or end < today:
            return False
        saved = self._cache.path(KIND, start, suffix).stat().st_mtime
        age = self._clock.now().timestamp() - saved
        return age > self._refresh_after.total_seconds()
