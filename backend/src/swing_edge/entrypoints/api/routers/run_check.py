"""The one write action of the API (ADR 0012): start the evening check. No orders, ever."""

from typing import Annotated

from fastapi import FastAPI, Header, HTTPException

from swing_edge.entrypoints.api.schemas import RunCheckOut
from swing_edge.infrastructure.daily_runner import DailyRunner


def add_run_check_routes(app: FastAPI, runner: DailyRunner) -> None:
    @app.get("/run-check", response_model=RunCheckOut)
    def state() -> RunCheckOut:
        return RunCheckOut(running=runner.running(), last_exit=runner.last_exit())

    @app.post("/run-check", response_model=RunCheckOut, status_code=202)
    def run(x_swing_edge: Annotated[str | None, Header()] = None) -> RunCheckOut:
        """The custom header stops other web pages from triggering it (no CORS is allowed)."""
        if x_swing_edge != "run-check":
            raise HTTPException(403, "missing X-Swing-Edge header")
        if not runner.start():
            raise HTTPException(409, "a check is already running")
        return RunCheckOut(running=True, last_exit=None)
