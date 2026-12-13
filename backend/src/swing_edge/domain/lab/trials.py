"""Lab trial log rules (ADR 0007): every try is recorded; 50 counted trials a quarter. Pure."""

from collections.abc import Set
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from swing_edge.core.errors import InvalidModelError, TrialBudgetError

TRIALS_PER_QUARTER = 50  # ADR 0007: user's budget
QUARTER_MONTHS = 3


class TrialSource(StrEnum):
    MANUAL = "manual"  # a spec file written by hand
    LLM = "llm"  # proposed by a model
    BASELINE = "baseline"  # momentum v2 as a spec: never counted


@dataclass(frozen=True, slots=True)
class LabTrial:
    run_at: datetime  # UTC
    spec_hash: str
    name: str
    source: TrialSource
    source_detail: str  # e.g. "llm:gemini-flash-latest"
    counted: bool
    oos_cagr: float | None
    sharpe: float | None
    max_dd: float | None
    v2_cagr: float | None
    dsr: float | None
    verdict: str  # candidate | fail | error

    def __post_init__(self) -> None:
        if self.run_at.tzinfo is None:
            raise InvalidModelError("run_at needs a timezone (UTC)")


def quarter_start(day: date) -> date:
    """First day of the calendar quarter holding `day`."""
    first_month = (day.month - 1) // QUARTER_MONTHS * QUARTER_MONTHS + 1
    return date(day.year, first_month, 1)


def budget_decision(spec_hash: str, source: TrialSource, counted_this_quarter: Set[str]) -> bool:
    """Whether a run counts as a new trial; raises `TrialBudgetError` if none are left.

    Baselines never count. A spec already counted this quarter (same rules, same hash)
    is a re-run and does not count again.
    """
    if source is TrialSource.BASELINE or spec_hash in counted_this_quarter:
        return False
    used = len(counted_this_quarter)
    if used >= TRIALS_PER_QUARTER:
        raise TrialBudgetError(
            f"trial budget used: {used} of {TRIALS_PER_QUARTER} this quarter; "
            "re-runs of tested specs and the baseline still work"
        )
    return True
