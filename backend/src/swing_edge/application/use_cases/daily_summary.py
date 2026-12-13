"""Use case: turn a job-chain result into a short alert text (spec: alert on failure)."""

from datetime import date

from swing_edge.application.jobs import ChainResult

_MARK = {"ok": "OK", "blocked": "BLOCKED", "failed": "FAILED", "skipped": "skipped"}


def summary_text(result: ChainResult, day: date) -> str:
    head = f"Swing Edge daily {day}: " + ("all steps OK" if result.ok else "STOPPED")
    lines = [head] + [f"{_MARK[s.status]:8s} {s.name}: {s.summary}" for s in result.steps]
    return "\n".join(lines)
