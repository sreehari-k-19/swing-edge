from collections.abc import Sequence
from datetime import date

from swing_edge.application.use_cases.load_events import load_events
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.events import CorporateEvent, EventKind


class Source:
    def events_for_year(self, year: int) -> list[CorporateEvent]:
        if year == 2016:
            raise DataSourceError("503")
        return [CorporateEvent("ABC", date(year, 7, 19), EventKind.RESULTS, date(year, 7, 11))]


class Repo:
    def __init__(self) -> None:
        self.years: dict[int, list[CorporateEvent]] = {}

    def replace_year(self, year: int, events: Sequence[CorporateEvent]) -> int:
        self.years[year] = list(events)
        return len(events)

    def events_between(self, start: date, end: date) -> list[CorporateEvent]:
        return [e for evs in self.years.values() for e in evs if start <= e.event_date <= end]


def test_loads_years_and_reports_failures() -> None:
    repo = Repo()
    report = load_events(Source(), repo, 2015, 2017)
    assert report.years == (2015, 2017)
    assert report.failed_years == (2016,)
    assert report.events == 2
    assert not report.ok
    assert sorted(repo.years) == [2015, 2017]
