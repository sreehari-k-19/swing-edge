"""CSV files for human review (data/review/)."""

import csv
from collections.abc import Sequence
from pathlib import Path

from swing_edge.domain.market.validation import DataIssue

_ISSUE_COLUMNS = ("day", "severity", "kind", "symbol", "detail")


def write_issues(path: Path, issues: Sequence[DataIssue]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(_ISSUE_COLUMNS)
        for i in issues:
            writer.writerow(
                [i.day.isoformat(), i.severity.value, i.kind.value, i.symbol or "", i.detail]
            )
