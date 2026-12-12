"""SQLite backup (spec: nightly backup). Uses SQLite's online backup API, safe while in use."""

import sqlite3
from datetime import date
from pathlib import Path

from sqlalchemy.engine import make_url

from swing_edge.core.errors import ConfigError

KEEP = 7  # newest copies kept


def backup_sqlite(db_url: str, target_dir: Path, day: date, keep: int = KEEP) -> Path:
    """Copy the database to target_dir/swing_edge_YYYYMMDD.db and prune old copies."""
    url = make_url(db_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise ConfigError("backup supports file-based SQLite databases only")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"swing_edge_{day:%Y%m%d}.db"
    src = sqlite3.connect(url.database)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    copies = sorted(target_dir.glob("swing_edge_*.db"))
    for old in copies[:-keep]:
        old.unlink()
    return target
