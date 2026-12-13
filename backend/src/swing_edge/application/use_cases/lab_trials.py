"""Use case: the lab's trial budget (ADR 0007). `today` is passed in, never read from a clock."""

from datetime import date

from swing_edge.application.ports.models import TrialLog
from swing_edge.domain.lab.trials import (
    TRIALS_PER_QUARTER,
    TrialSource,
    budget_decision,
    quarter_start,
)


def trial_counts(log: TrialLog, spec_hash: str, source: TrialSource, today: date) -> bool:
    """Whether this run counts; raises `TrialBudgetError` when the quarter's 50 are used."""
    return budget_decision(spec_hash, source, log.counted_since(quarter_start(today)))


def trials_used(log: TrialLog, today: date) -> tuple[int, int]:
    """(counted trials this quarter, budget)."""
    return len(log.counted_since(quarter_start(today))), TRIALS_PER_QUARTER
