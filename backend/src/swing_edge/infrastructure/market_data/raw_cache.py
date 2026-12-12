"""On-disk cache of raw downloaded files, so no day is ever fetched twice.

Layout: <root>/<kind>/<year>/<YYYYMMDD><suffix>. A `.missing` marker records a day
the source has confirmed has no file (weekend or holiday).
"""

from datetime import date
from pathlib import Path

_MISSING = ".missing"


class RawCache:
    def __init__(self, root: Path) -> None:
        self._root = root

    def path(self, kind: str, day: date, suffix: str) -> Path:
        return self._root / kind / f"{day.year}" / f"{day:%Y%m%d}{suffix}"

    def read(self, kind: str, day: date, suffix: str) -> bytes | None:
        file = self.path(kind, day, suffix)
        return file.read_bytes() if file.exists() else None

    def write(self, kind: str, day: date, suffix: str, data: bytes) -> None:
        """Atomic: write a temp file, then rename, so a crash never leaves half a file."""
        file = self.path(kind, day, suffix)
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(file.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(file)

    def is_marked_missing(self, kind: str, day: date) -> bool:
        return self.path(kind, day, _MISSING).exists()

    def mark_missing(self, kind: str, day: date) -> None:
        self.write(kind, day, _MISSING, b"")
