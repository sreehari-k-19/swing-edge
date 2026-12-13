from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from swing_edge.application.use_cases.lab_trials import trial_counts, trials_used
from swing_edge.core.errors import DataSourceError, TrialBudgetError
from swing_edge.domain.lab.trials import TRIALS_PER_QUARTER, LabTrial, TrialSource
from swing_edge.infrastructure.persistence.lab_trials import CsvTrialLog

DAY = datetime(2026, 12, 13, 10, tzinfo=UTC)


def trial(
    h: str, source: TrialSource = TrialSource.MANUAL, counted: bool = True, when: datetime = DAY
) -> LabTrial:
    return LabTrial(
        when, h, f"spec {h}", source, source.value, counted, 0.2, 1.0, 0.3, 0.165, None, "fail"
    )


def test_round_trip_and_empty(tmp_path: Path) -> None:
    log = CsvTrialLog(tmp_path / "review" / "lab_trials.csv")
    assert log.all() == [] and log.counted_since(date(2026, 10, 1)) == set()
    t = trial("a")
    log.append(t)
    log.append(trial("b", TrialSource.BASELINE, counted=False))
    assert log.all()[0] == t and len(log.all()) == 2
    assert log.counted_since(date(2026, 10, 1)) == {"a"}


def test_51st_counted_trial_is_refused(tmp_path: Path) -> None:
    log = CsvTrialLog(tmp_path / "t.csv")
    old = datetime(2026, 9, 30, 10, tzinfo=UTC)  # last quarter: does not use this budget
    log.append(trial("old", when=old))
    for i in range(TRIALS_PER_QUARTER):
        assert trial_counts(log, f"h{i}", TrialSource.LLM, DAY.date())
        log.append(trial(f"h{i}", TrialSource.LLM))
    assert trials_used(log, DAY.date()) == (50, 50)
    with pytest.raises(TrialBudgetError):
        trial_counts(log, "h-new", TrialSource.MANUAL, DAY.date())
    assert trial_counts(log, "h7", TrialSource.MANUAL, DAY.date()) is False  # re-run
    assert trial_counts(log, "base", TrialSource.BASELINE, DAY.date()) is False
    assert trial_counts(log, "h-new", TrialSource.MANUAL, date(2027, 1, 2)) is True  # new quarter


def test_bad_row_names_its_line(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    CsvTrialLog(path).append(trial("a"))
    path.write_text(path.read_text().replace(",manual,", ",nope,"))
    with pytest.raises(DataSourceError, match=":2: bad row"):
        CsvTrialLog(path).all()
