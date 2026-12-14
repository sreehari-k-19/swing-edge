import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from swing_edge.application.use_cases.lab_trials import trial_counts, trials_used
from swing_edge.core.errors import DataSourceError, TrialBudgetError
from swing_edge.domain.lab.spec import (
    Block,
    StrategySpec,
    WeightedBlock,
    momentum_v2_spec,
    spec_hash,
    spec_to_dict,
)
from swing_edge.domain.lab.trials import TRIALS_PER_QUARTER, LabTrial, TrialSource
from swing_edge.infrastructure.persistence.lab_trials import CsvTrialLog, tried_specs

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


def test_tried_specs_reads_rules_dedupes_and_skips_bad_files(tmp_path: Path) -> None:
    specs, ideas = tmp_path / "specs", tmp_path / "ideas"
    specs.mkdir()
    ideas.mkdir()
    v2 = momentum_v2_spec()
    calm = StrategySpec(
        name="Calm",
        idea="",
        blocks=(WeightedBlock(Block.MOM_6_1, 1.0), WeightedBlock(Block.VOL_60, -0.4)),
    )
    # no file for v2: the baseline's rules come from code
    (ideas / "calm.json").write_text(json.dumps(spec_to_dict(calm)))  # named by idea, not hash
    (ideas / "broken.json").write_text("{not json")
    trials = [
        trial(spec_hash(v2)),
        trial(spec_hash(calm)),
        trial("0000000000000000"),  # rules file lost
        trial(spec_hash(v2)),  # re-run moves to the end
    ]
    got = tried_specs(trials, [specs, ideas, tmp_path / "missing"])
    assert [(t.name, t.spec) for t in got] == [
        (f"spec {spec_hash(calm)}", calm),
        ("spec 0000000000000000", None),
        (f"spec {spec_hash(v2)}", v2),
    ]
