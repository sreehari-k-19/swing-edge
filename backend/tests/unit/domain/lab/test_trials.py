from datetime import UTC, date, datetime

import pytest

from swing_edge.core.errors import InvalidModelError, TrialBudgetError
from swing_edge.domain.lab.trials import (
    TRIALS_PER_QUARTER,
    LabTrial,
    TrialSource,
    budget_decision,
    quarter_start,
)


def test_quarter_start() -> None:
    assert quarter_start(date(2026, 12, 13)) == date(2026, 10, 1)
    assert quarter_start(date(2027, 1, 1)) == date(2027, 1, 1)
    assert quarter_start(date(2027, 6, 30)) == date(2027, 4, 1)


def test_budget_counts_new_specs_only() -> None:
    used = {f"h{i}" for i in range(TRIALS_PER_QUARTER - 1)}
    assert budget_decision("new", TrialSource.MANUAL, used) is True  # the 50th: allowed
    full = used | {"new"}
    with pytest.raises(TrialBudgetError, match="50 of 50"):
        budget_decision("another", TrialSource.LLM, full)  # the 51st: refused
    assert budget_decision("h3", TrialSource.MANUAL, full) is False  # re-run: not counted
    assert budget_decision("x", TrialSource.BASELINE, full) is False  # baseline: free


def test_trial_record_validation() -> None:
    t = LabTrial(
        datetime(2026, 12, 13, 10, tzinfo=UTC),
        "abc",
        "Calm momentum",
        TrialSource.LLM,
        "llm:gemini",
        True,
        0.18,
        0.95,
        0.31,
        0.165,
        0.97,
        "candidate",
    )
    assert t.counted and t.verdict == "candidate"
    with pytest.raises(InvalidModelError):
        LabTrial(
            datetime(2026, 12, 13, 10),  # noqa: DTZ001 - naive on purpose
            "abc",
            "x",
            TrialSource.MANUAL,
            "manual",
            True,
            None,
            None,
            None,
            None,
            None,
            "fail",
        )
