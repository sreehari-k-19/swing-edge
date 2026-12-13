"""Use case: collect company news/filings into the database (Phase 2 AI plan, step 1)."""

from collections.abc import Set
from dataclasses import dataclass
from datetime import date, timedelta

from swing_edge.application.ports.market_data import NewsSource
from swing_edge.application.ports.repositories import (
    NewsRepository,
    PaperRepository,
    UniverseRepository,
)
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger

WINDOW_DAYS = 7  # one request per week of filings (tested complete, about 2,000 rows)

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class NewsReport:
    windows: int
    fetched: int
    added: int
    failed: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.failed


def collect_news(
    source: NewsSource,
    repo: NewsRepository,
    keep: Set[str],
    start: date,
    end: date,
) -> NewsReport:
    """Fetch [start, end] week by week; store items whose symbol is in `keep`."""
    windows = fetched = added = 0
    failed: list[str] = []
    day = start
    while day <= end:
        last = min(day + timedelta(days=WINDOW_DAYS - 1), end)
        windows += 1
        try:
            items = source.window(day, last)
        except DataSourceError as exc:
            log.warning("news_window_failed", start=str(day), end=str(last), error=str(exc))
            failed.append(f"{day}..{last}")
        else:
            wanted = [i for i in items if i.symbol in keep]
            fetched += len(items)
            added += repo.add(wanted)
        day = last + timedelta(days=1)
    return NewsReport(windows, fetched, added, tuple(failed))


def news_symbols(
    universe: UniverseRepository, paper: PaperRepository | None, start: date, end: date
) -> set[str]:
    """Every stock in the universe at any time in [start, end], plus paper holdings."""
    symbols: set[str] = set()
    for members in universe.members_between(start, end).values():
        symbols |= members
    if paper is not None and paper.account() is not None:
        symbols |= set(paper.positions())
    return symbols
