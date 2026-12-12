"""Use case: load corporate events (results, board meetings, ex-dates) per year."""

from dataclasses import dataclass

from swing_edge.application.ports.market_data import EventSource
from swing_edge.application.ports.repositories import EventRepository
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class EventsReport:
    years: tuple[int, ...]
    events: int
    failed_years: tuple[int, ...]

    @property
    def ok(self) -> bool:
        return not self.failed_years


def load_events(source: EventSource, repo: EventRepository, first: int, last: int) -> EventsReport:
    """Replace stored events year by year; a failed year is reported and left unchanged."""
    loaded: list[int] = []
    failed: list[int] = []
    total = 0
    for year in range(first, last + 1):
        try:
            events = source.events_for_year(year)
        except DataSourceError as exc:
            log.error("events_failed", year=year, error=str(exc))
            failed.append(year)
            continue
        total += repo.replace_year(year, events)
        loaded.append(year)
        log.info("events_year", year=year, events=len(events))
    return EventsReport(tuple(loaded), total, tuple(failed))
