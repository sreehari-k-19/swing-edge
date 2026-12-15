"""Start `swing-edge daily` in its own process (ADR 0012). It places no orders."""

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from swing_edge.infrastructure.job_lock import is_locked

COMMAND = (str(Path(sys.executable).parent / "swing-edge"), "daily")


class DailyRunner:
    def __init__(self, data_dir: Path, command: Sequence[str] = COMMAND) -> None:
        self.lock_path = data_dir / "daily.lock"
        self._log_path = data_dir / "logs" / "daily.log"
        self._command = tuple(command)
        self._process: subprocess.Popen[bytes] | None = None

    def running(self) -> bool:
        started = self._process is not None and self._process.poll() is None
        return started or is_locked(self.lock_path)

    def last_exit(self) -> int | None:
        """Exit code of the last run started here; None while running or if none."""
        return None if self._process is None else self._process.poll()

    def start(self) -> bool:
        """False if a run is already going."""
        if self.running():
            return False
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        with self._log_path.open("ab") as log_file:
            self._process = subprocess.Popen(
                self._command, stdout=log_file, stderr=subprocess.STDOUT
            )
        return True
