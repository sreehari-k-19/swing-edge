"""SQLite backup (spec: nightly backup). Uses SQLite's online backup API, safe while in use."""

import gzip
import shutil
import sqlite3
from datetime import date
from pathlib import Path

from sqlalchemy.engine import make_url

from swing_edge.core.errors import ConfigError

KEEP = 7  # newest copies kept


def backup_sqlite(db_url: str, target_dir: Path, day: date, keep: int = KEEP) -> Path:
    """Copy the database to target_dir/swing_edge_YYYYMMDD.db.gz (gzip) and prune old copies.

    The SQLite online backup makes a consistent copy even while jobs write; it is then
    compressed (about a third of the size). Older plain `.db` copies count toward `keep`.
    """
    url = make_url(db_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise ConfigError("backup supports file-based SQLite databases only")
    target_dir.mkdir(parents=True, exist_ok=True)
    plain = target_dir / f"swing_edge_{day:%Y%m%d}.db.tmp"
    target = target_dir / f"swing_edge_{day:%Y%m%d}.db.gz"
    src = sqlite3.connect(url.database)
    dst = sqlite3.connect(plain)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    with plain.open("rb") as raw, gzip.open(target, "wb", compresslevel=6) as packed:
        shutil.copyfileobj(raw, packed)
    plain.unlink()
    copies = sorted(
        [*target_dir.glob("swing_edge_*.db"), *target_dir.glob("swing_edge_*.db.gz")],
        key=lambda p: p.name.split(".")[0],
    )
    for old in copies[:-keep]:
        old.unlink()
    return target


def restore_backup(backup: Path, target: Path) -> None:
    """Unpack a `.db.gz` backup into a database file (the target must not exist)."""
    if target.exists():
        raise ConfigError(f"{target} exists; restore into a new file, then swap it in yourself")
    with gzip.open(backup, "rb") as packed, target.open("wb") as raw:
        shutil.copyfileobj(packed, raw)
