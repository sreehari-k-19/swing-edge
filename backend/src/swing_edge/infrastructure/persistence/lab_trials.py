"""Lab trial log as a CSV file (ADR 0007): `data/review/lab_trials.csv`, append only."""

import csv
from datetime import date, datetime
from pathlib import Path

from swing_edge.core.errors import DataSourceError
from swing_edge.domain.lab.trials import LabTrial, TrialSource

COLUMNS = (
    "run_at", "spec_hash", "name", "source", "source_detail", "counted",
    "oos_cagr", "sharpe", "max_dd", "v2_cagr", "dsr", "verdict",
)  # fmt: skip


class CsvTrialLog:
    """`TrialLog` on a CSV file; never rewrites old rows."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def append(self, trial: LabTrial) -> None:
        new = not self._path.exists()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", newline="") as handle:
            writer = csv.writer(handle)
            if new:
                writer.writerow(COLUMNS)
            writer.writerow(
                [
                    trial.run_at.isoformat(timespec="seconds"),
                    trial.spec_hash,
                    trial.name,
                    trial.source.value,
                    trial.source_detail,
                    int(trial.counted),
                    *(_cell(v) for v in (trial.oos_cagr, trial.sharpe, trial.max_dd)),
                    *(_cell(v) for v in (trial.v2_cagr, trial.dsr)),
                    trial.verdict,
                ]
            )

    def all(self) -> list[LabTrial]:
        if not self._path.exists():
            return []
        out = []
        with self._path.open(newline="") as handle:
            for line_no, row in enumerate(csv.DictReader(handle), start=2):
                try:
                    out.append(_trial(row))
                except (KeyError, ValueError) as exc:
                    raise DataSourceError(f"{self._path}:{line_no}: bad row: {exc}") from exc
        return out

    def counted_since(self, day: date) -> set[str]:
        return {t.spec_hash for t in self.all() if t.counted and t.run_at.date() >= day}


def _cell(value: float | None) -> str:
    return "" if value is None else f"{value:.6f}"


def _num(text: str) -> float | None:
    return float(text) if text else None


def _trial(row: dict[str, str]) -> LabTrial:
    return LabTrial(
        run_at=datetime.fromisoformat(row["run_at"]),
        spec_hash=row["spec_hash"],
        name=row["name"],
        source=TrialSource(row["source"]),
        source_detail=row["source_detail"],
        counted=row["counted"] == "1",
        oos_cagr=_num(row["oos_cagr"]),
        sharpe=_num(row["sharpe"]),
        max_dd=_num(row["max_dd"]),
        v2_cagr=_num(row["v2_cagr"]),
        dsr=_num(row["dsr"]),
        verdict=row["verdict"],
    )
