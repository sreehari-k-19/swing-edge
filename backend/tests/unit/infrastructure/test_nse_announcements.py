import gzip
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from swing_edge.core.clock import FixedClock
from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.market_data.nse_announcements import (
    MAX_TEXT,
    NseAnnouncementSource,
    announcements_url,
    parse_announcements,
)
from swing_edge.infrastructure.market_data.raw_cache import RawCache

FIXTURE = Path(__file__).parents[2] / "fixtures" / "nse_announcements.json"


def test_parse_real_rows() -> None:
    items = parse_announcements(FIXTURE.read_bytes())
    assert [(i.symbol, i.uid) for i in items] == [
        ("JINDALPOLY", "nse:106885762"),
        ("GLENMARK", "nse:106885764"),
    ]  # duplicate, bad date and bad ticker rows dropped
    g = items[1]
    assert g.published_at == datetime(2026, 12, 12, 22, 33, 18, tzinfo=UTC)  # 04:03 IST
    assert g.known_from == date(2026, 12, 13)
    assert g.title.endswith(": Press Release") and g.category == "Press Release"
    assert len(g.text) <= MAX_TEXT and g.url and g.url.startswith("https://")


def test_parse_rejects_non_list() -> None:
    with pytest.raises(DataSourceError):
        parse_announcements(b"{}")
    with pytest.raises(DataSourceError):
        parse_announcements(b"<html>")


class Fetcher:
    def __init__(self, data: bytes | None) -> None:
        self.data, self.urls = data, []  # type: ignore[var-annotated]

    def get(self, url: str) -> bytes | None:
        self.urls.append(url)
        return self.data


def clock(day: date) -> FixedClock:
    return FixedClock(datetime(day.year, day.month, day.day, 13, 0, tzinfo=UTC))


def test_window_caches_settled_windows_forever(tmp_path: Path) -> None:
    fetcher = Fetcher(FIXTURE.read_bytes())
    cache = RawCache(tmp_path)
    old = NseAnnouncementSource(fetcher, cache, clock(date(2026, 12, 13)))
    start, end = date(2026, 11, 1), date(2026, 11, 7)
    assert len(old.window(start, end)) == 2
    assert len(old.window(start, end)) == 2
    assert fetcher.urls == [announcements_url(start, end)]
    later = NseAnnouncementSource(fetcher, cache, clock(date(2026, 12, 20)))
    later.window(start, end)
    assert len(fetcher.urls) == 1  # settled: still from the cache
    stored = cache.read("nse_announcements", start, ".to20261107.json.gz")
    assert stored is not None and gzip.decompress(stored) == FIXTURE.read_bytes()


def test_recent_window_refetched_once_a_day(tmp_path: Path) -> None:
    fetcher = Fetcher(FIXTURE.read_bytes())
    cache = RawCache(tmp_path)
    start, end = date(2026, 12, 10), date(2026, 12, 13)
    NseAnnouncementSource(fetcher, cache, clock(date(2026, 12, 13))).window(start, end)
    NseAnnouncementSource(fetcher, cache, clock(date(2026, 12, 13))).window(start, end)
    NseAnnouncementSource(fetcher, cache, clock(date(2026, 12, 14))).window(start, end)
    assert len(fetcher.urls) == 2


def test_missing_or_broken_response_is_not_cached(tmp_path: Path) -> None:
    cache = RawCache(tmp_path)
    with pytest.raises(DataSourceError):
        NseAnnouncementSource(Fetcher(None), cache, clock(date(2026, 12, 13))).window(
            date(2026, 11, 1), date(2026, 11, 7)
        )
    with pytest.raises(DataSourceError):
        NseAnnouncementSource(Fetcher(b"<html>"), cache, clock(date(2026, 12, 13))).window(
            date(2026, 11, 1), date(2026, 11, 7)
        )
    assert not list(tmp_path.rglob("*.gz"))


def test_refresh_after_refetches_today_only_when_old(tmp_path: Path) -> None:
    fetcher = Fetcher(FIXTURE.read_bytes())
    cache = RawCache(tmp_path)
    start, end = date(2026, 12, 10), date(2026, 12, 13)
    now = clock(date(2026, 12, 13))
    polite = NseAnnouncementSource(fetcher, cache, now)
    fresh = NseAnnouncementSource(fetcher, cache, now, refresh_after=timedelta(minutes=15))
    polite.window(start, end)
    fresh.window(start, end)
    assert len(fetcher.urls) == 1  # just saved: no refetch
    path = cache.path("nse_announcements", start, ".to20261213.asof20261213.json.gz")
    old = now.now().timestamp() - 20 * 60
    os.utime(path, (old, old))
    polite.window(start, end)
    assert len(fetcher.urls) == 1  # once-a-day mode keeps the copy
    fresh.window(start, end)
    assert len(fetcher.urls) == 2  # 20 minutes old: refetched
    past = (date(2026, 11, 1), date(2026, 11, 7))
    fresh.window(*past)
    fresh.window(*past)
    assert len(fetcher.urls) == 3  # settled windows are never refetched
