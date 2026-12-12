"""Hand-kept corporate actions CSV and the review list of unexplained price gaps.

`data/manual/corp_actions.csv` columns: symbol,ex_date,kind,ratio
(kind = split | bonus; ratio = shares after / shares before, e.g. 2 for a 1:1 bonus).
"""

import csv
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.domain.market.adjustment import ActionKind, CorporateAction, GapSuspect

SOURCE = "manual"
_ACTION_COLUMNS = ("symbol", "ex_date", "kind", "ratio")
_SUSPECT_COLUMNS = ("symbol", "ex_date", "prev_close", "open", "implied_ratio", "matched_ratio")


def read_manual_actions(path: Path) -> list[CorporateAction]:
    """Actions from the CSV; empty if the file does not exist."""
    if not path.exists():
        return []
    actions = []
    with path.open(newline="") as handle:
        for line_no, row in enumerate(csv.DictReader(handle), start=2):
            try:
                actions.append(
                    CorporateAction(
                        symbol=row["symbol"].strip(),
                        ex_date=date.fromisoformat(row["ex_date"].strip()),
                        kind=ActionKind(row["kind"].strip().lower()),
                        ratio=float(row["ratio"]),
                        source=SOURCE,
                    )
                )
            except (KeyError, ValueError, InvalidModelError) as exc:
                raise DataSourceError(f"{path}:{line_no}: bad row {row}: {exc}") from exc
    return actions


def write_manual_template(path: Path) -> None:
    """Create an empty CSV with the header, if missing."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(",".join(_ACTION_COLUMNS) + "\n")


def write_suspects(path: Path, suspects: Sequence[GapSuspect]) -> None:
    """Review list: gaps no source explains. Real ones go into the manual CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(_SUSPECT_COLUMNS)
        for s in suspects:
            writer.writerow(
                [
                    s.symbol,
                    s.ex_date.isoformat(),
                    s.prev_close,
                    s.open,
                    round(s.implied_ratio, 4),
                    "" if s.matched_ratio is None else round(s.matched_ratio, 4),
                ]
            )
