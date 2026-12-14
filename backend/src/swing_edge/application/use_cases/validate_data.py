"""Use cases: validate one day before signals run, and summarise a date range (Gate A)."""

import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from swing_edge.application.ports.market_data import BackupCloseSource
from swing_edge.application.ports.repositories import (
    IndexRepository,
    PriceRepository,
    UniverseRepository,
)
from swing_edge.core.clock import market_date, to_ist
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50
from swing_edge.domain.market.validation import (
    DataIssue,
    IssueKind,
    Severity,
    check_big_moves,
    check_freshness,
    check_indices,
    check_missing,
    check_source_gap,
    is_blocking,
)

REQUIRED_INDICES = frozenset({NIFTY_50, INDIA_VIX})  # regime gate inputs
BACKUP_SAMPLE_SIZE = 30
# NSE publishes end-of-day files by early evening; before this hour, today is not expected.
PUBLISH_HOUR_IST = 19

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DayReport:
    day: date
    issues: tuple[DataIssue, ...]

    @property
    def blocking(self) -> bool:
        return is_blocking(list(self.issues))


@dataclass(frozen=True, slots=True)
class RangeReport:
    start: date
    end: date
    days: int
    expected_pairs: int
    missing_pairs: int
    blocking_days: tuple[date, ...]
    issues: tuple[DataIssue, ...]

    @property
    def missing_share(self) -> float:
        return self.missing_pairs / self.expected_pairs if self.expected_pairs else 0.0


def expected_data_day(now: datetime) -> date:
    """Latest weekday whose end-of-day files should be published by `now`."""
    day = market_date(now)
    if to_ist(now).hour < PUBLISH_HOUR_IST:
        day -= timedelta(days=1)
    while day.weekday() >= 5:  # noqa: PLR2004 - Sat/Sun
        day -= timedelta(days=1)
    return day


def validate_day(
    day: date,
    prices: PriceRepository,
    universe: UniverseRepository,
    indices: IndexRepository,
    backup: BackupCloseSource | None,
    *,
    now: datetime,
) -> DayReport:
    """All checks for one day, including backup comparison and freshness."""
    issues = _core_checks(day, prices, universe, indices)
    if backup is not None:
        issues += _backup_check(day, prices, universe, backup)
    issues += check_freshness(prices.latest_trade_date(), expected_data_day(now))
    report = DayReport(day, tuple(issues))
    log.info("validate_day", day=str(day), issues=len(issues), blocking=report.blocking)
    return report


def validate_range(
    start: date,
    end: date,
    prices: PriceRepository,
    universe: UniverseRepository,
    indices: IndexRepository,
) -> RangeReport:
    """Missing candles, big moves and index gaps for every market day in [start, end]."""
    days = sorted(prices.trade_dates(start, end))
    issues: list[DataIssue] = []
    expected_pairs = missing_pairs = 0
    blocking: list[date] = []
    for day in days:
        day_issues = _core_checks(day, prices, universe, indices)
        prev = prices.previous_trade_date(day)
        expected = len(universe.members_on(prev)) if prev else 0
        expected_pairs += expected
        missing_pairs += sum(i.kind is IssueKind.MISSING_CANDLE for i in day_issues)
        if is_blocking(day_issues):
            blocking.append(day)
        issues += day_issues
    report = RangeReport(
        start, end, len(days), expected_pairs, missing_pairs, tuple(blocking), tuple(issues)
    )
    log.info(
        "validate_range",
        days=report.days,
        missing_share=round(report.missing_share, 5),
        blocking_days=len(blocking),
    )
    return report


def _core_checks(
    day: date, prices: PriceRepository, universe: UniverseRepository, indices: IndexRepository
) -> list[DataIssue]:
    issues = check_indices(day, REQUIRED_INDICES, indices.names_on(day))
    prev = prices.previous_trade_date(day)
    if prev is None:
        return issues
    expected = set(universe.members_on(prev))
    today = prices.closes_on(day, adjusted=True)
    before = prices.closes_on(prev, adjusted=True)
    issues += check_missing(day, expected, set(today))
    issues += check_big_moves(day, {s: c for s, c in before.items() if s in expected}, today)
    return issues


def _backup_check(
    day: date, prices: PriceRepository, universe: UniverseRepository, backup: BackupCloseSource
) -> list[DataIssue]:
    today = prices.closes_on(day, adjusted=True)
    pool = sorted(set(universe.members_on(day)) & set(today))
    # Seeded by the date: the same day always samples the same stocks (reproducible).
    sample = sorted(random.Random(day.toordinal()).sample(pool, min(BACKUP_SAMPLE_SIZE, len(pool))))
    try:
        backup_closes = backup.closes_for(sample, day)
    except DataSourceError as exc:
        return [DataIssue(IssueKind.BACKUP_UNAVAILABLE, Severity.WARNING, day, None, str(exc))]
    if sample and not backup_closes:
        detail = f"backup source returned no closes for {len(sample)} sampled stocks"
        return [DataIssue(IssueKind.BACKUP_UNAVAILABLE, Severity.WARNING, day, None, detail)]
    return check_source_gap(day, {s: today[s] for s in sample}, backup_closes)
