"""Hand-kept corporate actions CSV and the review list of unexplained price gaps.

`data/manual/corp_actions.csv` columns: symbol,ex_date,kind,ratio
(kind = split | bonus | demerger | special_dividend; ratio = price before / price after,
e.g. 2 for a 1:1 bonus).

`data/manual/confirmed_gaps.csv` columns: symbol,ex_date,note. Gaps a human checked and
found to be real moves (kept as they are); they leave the review list.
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


def read_confirmed_gaps(path: Path) -> frozenset[tuple[str, date]]:
    """(symbol, ex_date) of gaps confirmed as real moves; empty if the file is missing."""
    if not path.exists():
        return frozenset()
    out = set()
    with path.open(newline="") as handle:
        for line_no, row in enumerate(csv.DictReader(handle), start=2):
            try:
                out.add((row["symbol"].strip(), date.fromisoformat(row["ex_date"].strip())))
            except (KeyError, ValueError) as exc:
                raise DataSourceError(f"{path}:{line_no}: bad row {row}: {exc}") from exc
    return frozenset(out)


def write_suspects(
    path: Path,
    suspects: Sequence[GapSuspect],
    confirmed: frozenset[tuple[str, date]] = frozenset(),
) -> None:
    """Review list: gaps no source explains, minus gaps a human confirmed as real moves."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(_SUSPECT_COLUMNS)
        for s in suspects:
            if (s.symbol, s.ex_date) in confirmed:
                continue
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
