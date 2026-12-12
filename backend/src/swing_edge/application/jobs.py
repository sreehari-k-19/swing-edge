"""Job runner: run named steps in order, record each in the job log, stop at the first failure.

Every step is a callable returning a short summary, or raising. A step that reports
`blocking=True` (e.g. stale data) also stops the chain: later steps must not run on bad data.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from swing_edge.core.clock import Clock
from swing_edge.core.log import get_logger

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class StepOutcome:
    summary: str
    blocking: bool = False


@dataclass(frozen=True, slots=True)
class Step:
    name: str
    run: Callable[[], StepOutcome]


@dataclass(frozen=True, slots=True)
class StepRecord:
    name: str
    status: str  # ok | blocked | failed | skipped
    summary: str
    started_at: datetime
    finished_at: datetime | None


class JobLog(Protocol):
    def record(self, rec: StepRecord) -> None:
        """Store one step's outcome."""
        ...


@dataclass(frozen=True, slots=True)
class ChainResult:
    steps: tuple[StepRecord, ...]

    @property
    def ok(self) -> bool:
        return all(s.status == "ok" for s in self.steps)


def run_chain(steps: Sequence[Step], job_log: JobLog, clock: Clock) -> ChainResult:
    """Run steps in order; after a failure or block, the rest are recorded as skipped."""
    records: list[StepRecord] = []
    stopped = False
    for step in steps:
        started = clock.now()
        if stopped:
            rec = StepRecord(step.name, "skipped", "earlier step did not pass", started, None)
        else:
            rec = _run_one(step, started, clock)
            stopped = rec.status != "ok"
        job_log.record(rec)
        records.append(rec)
        log.info("job_step", step=step.name, status=rec.status, summary=rec.summary)
    return ChainResult(tuple(records))


def _run_one(step: Step, started: datetime, clock: Clock) -> StepRecord:
    try:
        outcome = step.run()
    # A job runner must record any failure and stop the chain instead of crashing.
    except Exception as exc:
        return StepRecord(step.name, "failed", f"{type(exc).__name__}: {exc}", started, clock.now())
    status = "blocked" if outcome.blocking else "ok"
    return StepRecord(step.name, status, outcome.summary, started, clock.now())
