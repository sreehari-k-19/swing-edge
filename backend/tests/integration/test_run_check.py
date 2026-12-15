"""The dashboard's "Run check now" (ADR 0012): header required, one run at a time."""

import sys
from datetime import date, datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from swing_edge.domain.portfolio.rebalance import open_may_have_passed
from swing_edge.entrypoints.api.routers.run_check import add_run_check_routes
from swing_edge.infrastructure.daily_runner import DailyRunner
from swing_edge.infrastructure.job_lock import job_lock

HEADER = {"X-Swing-Edge": "run-check"}


def _client(tmp_path: Path) -> tuple[TestClient, DailyRunner]:
    runner = DailyRunner(tmp_path, command=(sys.executable, "-c", "print('ran')"))
    app = FastAPI()
    add_run_check_routes(app, runner)
    return TestClient(app), runner


def test_needs_header(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    assert client.post("/run-check").status_code == 403
    assert client.get("/run-check").json() == {"running": False, "last_exit": None}


def test_runs_and_logs(tmp_path: Path) -> None:
    client, runner = _client(tmp_path)
    assert client.post("/run-check", headers=HEADER).status_code == 202
    assert runner._process is not None
    runner._process.wait(timeout=10)
    assert client.get("/run-check").json() == {"running": False, "last_exit": 0}
    assert "ran" in (tmp_path / "logs" / "daily.log").read_text()


def test_refuses_while_the_timer_job_runs(tmp_path: Path) -> None:
    client, runner = _client(tmp_path)
    with job_lock(runner.lock_path) as mine:
        assert mine
        assert client.post("/run-check", headers=HEADER).status_code == 409


def test_late_flag_skips_the_weekend() -> None:
    friday = date(2026, 12, 11)
    assert not open_may_have_passed(friday, datetime(2026, 12, 14, 9, 14))  # noqa: DTZ001
    assert open_may_have_passed(friday, datetime(2026, 12, 14, 9, 15))  # noqa: DTZ001
