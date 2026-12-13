from datetime import UTC, datetime

from swing_edge.application.jobs import Step, StepOutcome, StepRecord, run_chain
from swing_edge.core.clock import FixedClock

CLOCK = FixedClock(datetime(2026, 12, 12, 13, tzinfo=UTC))


class Log:
    def __init__(self) -> None:
        self.records: list[StepRecord] = []

    def record(self, rec: StepRecord) -> None:
        self.records.append(rec)


def boom() -> StepOutcome:
    raise RuntimeError("NSE down")


def test_all_ok() -> None:
    log = Log()
    result = run_chain([Step("a", lambda: StepOutcome("fine"))], log, CLOCK)
    assert result.ok and [r.status for r in log.records] == ["ok"]


def test_failure_stops_chain_and_is_recorded() -> None:
    log = Log()
    steps = [
        Step("a", lambda: StepOutcome("fine")),
        Step("b", boom),
        Step("c", lambda: StepOutcome("x")),
    ]
    result = run_chain(steps, log, CLOCK)
    assert not result.ok
    assert [(r.name, r.status) for r in result.steps] == [
        ("a", "ok"),
        ("b", "failed"),
        ("c", "skipped"),
    ]
    assert "RuntimeError: NSE down" in result.steps[1].summary


def test_blocking_check_stops_chain() -> None:
    steps = [
        Step("validate", lambda: StepOutcome("stale", blocking=True)),
        Step("signals", lambda: StepOutcome("x")),
    ]
    result = run_chain(steps, Log(), CLOCK)
    assert [r.status for r in result.steps] == ["blocked", "skipped"]
