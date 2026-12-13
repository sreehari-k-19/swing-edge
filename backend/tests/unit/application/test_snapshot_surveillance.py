from collections.abc import Sequence
from datetime import date

from swing_edge.application.use_cases.ingest_prices import ingest_bans
from swing_edge.application.use_cases.snapshot_surveillance import snapshot_surveillance
from swing_edge.domain.signals.quality import BanEntry, SurveillanceEntry

D = date(2026, 12, 11)


class Repo:
    def __init__(self) -> None:
        self.saved: list[SurveillanceEntry] = []

    def replace_day(self, as_of: date, entries: Sequence[SurveillanceEntry]) -> int:
        self.saved = list(entries)
        return len(entries)

    def symbols_on(self, day: date) -> set[str] | None:
        return None


class Source:
    def entries_on(self, as_of: date) -> list[SurveillanceEntry]:
        return [SurveillanceEntry(as_of, "ABC", "GSM Stage I")]


def test_snapshot() -> None:
    repo = Repo()
    assert snapshot_surveillance(Source(), repo, D) == 1
    assert repo.saved[0].symbol == "ABC"


class Bans:
    def __init__(self) -> None:
        self.rows: list[BanEntry] = []

    def upsert_bans(self, entries: Sequence[BanEntry]) -> int:
        self.rows += entries
        return len(entries)

    def banned_on(self, day: date) -> set[str]:
        return {e.symbol for e in self.rows if e.trade_date == day}

    def trade_dates(self, start: date, end: date) -> set[date]:
        return {e.trade_date for e in self.rows}


class BanSrc:
    def bans_for(self, day: date) -> list[BanEntry] | None:
        return [BanEntry(day, "XYZ")] if day.weekday() < 5 else None


def test_ingest_bans() -> None:
    bans = Bans()
    report = ingest_bans(BanSrc(), bans, date(2026, 12, 11), date(2026, 12, 13))
    assert report.rows == 1 and report.no_file == 2
    assert bans.banned_on(date(2026, 12, 11)) == {"XYZ"}
