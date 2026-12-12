"""Data validation rules (spec: data layer, validation rules). Pure functions.

ERROR issues block signals for the day; WARNING issues are reported for review.
"""

from collections.abc import Mapping, Set
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

# spec: price moves over 20% in a day are checked. NSE price bands cap most stocks at 20%,
# so a bigger adjusted move usually means a missing corporate action or bad data.
MAX_DAILY_MOVE = 0.20
# spec: primary vs backup close gap over 0.5% raises an alert.
MAX_SOURCE_GAP = 0.005
# Share of the universe allowed to miss a candle, or to mismatch the backup, before blocking.
MAX_MISSING_SHARE = 0.05
MAX_MISMATCH_SHARE = 0.10
# Weekdays without data tolerated before data counts as stale (one exchange holiday).
MAX_MISSED_WEEKDAYS = 1


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class IssueKind(StrEnum):
    MISSING_CANDLE = "missing_candle"
    TOO_MANY_MISSING = "too_many_missing"
    BIG_MOVE = "big_move"
    SOURCE_MISMATCH = "source_mismatch"
    TOO_MANY_MISMATCHES = "too_many_mismatches"
    BACKUP_UNAVAILABLE = "backup_unavailable"
    MISSING_INDEX = "missing_index"
    STALE_DATA = "stale_data"


@dataclass(frozen=True, slots=True)
class DataIssue:
    kind: IssueKind
    severity: Severity
    day: date
    symbol: str | None
    detail: str


def check_missing(day: date, expected: Set[str], traded: Set[str]) -> list[DataIssue]:
    """Universe stocks (from the previous market day) with no candle on `day`."""
    missing = sorted(expected - traded)
    issues = [
        DataIssue(IssueKind.MISSING_CANDLE, Severity.WARNING, day, s, "no candle") for s in missing
    ]
    if expected and len(missing) / len(expected) > MAX_MISSING_SHARE:
        detail = f"{len(missing)} of {len(expected)} universe stocks missing"
        issues.append(DataIssue(IssueKind.TOO_MANY_MISSING, Severity.ERROR, day, None, detail))
    return issues


def check_big_moves(
    day: date, prev_close: Mapping[str, float], close: Mapping[str, float]
) -> list[DataIssue]:
    """Adjusted close-to-close moves above 20% for stocks present on both days."""
    issues = []
    for symbol in sorted(prev_close.keys() & close.keys()):
        move = close[symbol] / prev_close[symbol] - 1
        if abs(move) > MAX_DAILY_MOVE:
            detail = f"{move:+.1%} ({prev_close[symbol]:.2f} -> {close[symbol]:.2f})"
            issues.append(DataIssue(IssueKind.BIG_MOVE, Severity.WARNING, day, symbol, detail))
    return issues


def check_source_gap(
    day: date, primary: Mapping[str, float], backup: Mapping[str, float]
) -> list[DataIssue]:
    """Closes that differ from the backup source by more than 0.5%."""
    compared = sorted(primary.keys() & backup.keys())
    issues = []
    for symbol in compared:
        gap = abs(primary[symbol] / backup[symbol] - 1)
        if gap > MAX_SOURCE_GAP:
            detail = f"gap {gap:.2%} (nse {primary[symbol]:.2f}, backup {backup[symbol]:.2f})"
            issues.append(
                DataIssue(IssueKind.SOURCE_MISMATCH, Severity.WARNING, day, symbol, detail)
            )
    if compared and len(issues) / len(compared) > MAX_MISMATCH_SHARE:
        detail = f"{len(issues)} of {len(compared)} sampled closes disagree"
        issues.append(DataIssue(IssueKind.TOO_MANY_MISMATCHES, Severity.ERROR, day, None, detail))
    return issues


def check_indices(day: date, required: Set[str], present: Set[str]) -> list[DataIssue]:
    """Indices the regime gate needs (e.g. NIFTY 50, INDIA VIX) must exist for the day."""
    return [
        DataIssue(IssueKind.MISSING_INDEX, Severity.ERROR, day, None, f"{name} missing")
        for name in sorted(required - present)
    ]


def check_freshness(latest: date | None, expected: date) -> list[DataIssue]:
    """Stale if more than one weekday between the latest data and the expected day lacks data."""
    if latest is None:
        return [DataIssue(IssueKind.STALE_DATA, Severity.ERROR, expected, None, "no data at all")]
    missed = _weekdays_between(latest, expected)
    if missed > MAX_MISSED_WEEKDAYS:
        detail = f"latest data {latest}, expected {expected} ({missed} weekdays missing)"
        return [DataIssue(IssueKind.STALE_DATA, Severity.ERROR, expected, None, detail)]
    return []


def is_blocking(issues: list[DataIssue]) -> bool:
    return any(i.severity is Severity.ERROR for i in issues)


def _weekdays_between(after: date, up_to: date) -> int:
    """Weekdays in (after, up_to]."""
    count = 0
    day = after + timedelta(days=1)
    while day <= up_to:
        count += day.weekday() < 5  # noqa: PLR2004 - Mon-Fri
        day += timedelta(days=1)
    return count
