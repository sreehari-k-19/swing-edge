from datetime import UTC, date, datetime

from swing_edge.application.jobs import ChainResult, StepRecord
from swing_edge.application.use_cases.daily_summary import summary_text

AT = datetime(2026, 12, 12, 13, tzinfo=UTC)


def test_summary_ok_and_stopped() -> None:
    ok = ChainResult((StepRecord("load", "ok", "loaded", AT, AT),))
    assert summary_text(ok, date(2026, 12, 12)).startswith(
        "Swing Edge daily 2026-12-12: all steps OK"
    )
    bad = ChainResult(
        (StepRecord("load", "ok", "x", AT, AT), StepRecord("validate", "blocked", "stale", AT, AT))
    )
    text = summary_text(bad, date(2026, 12, 12))
    assert "STOPPED" in text and "BLOCKED  validate: stale" in text
