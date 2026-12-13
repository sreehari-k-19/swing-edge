import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

from swing_edge.core.errors import ConfigError
from swing_edge.infrastructure.persistence.backup import backup_sqlite, restore_backup

pytestmark = pytest.mark.integration


def test_backup_copies_and_prunes(tmp_path: Path) -> None:
    db = tmp_path / "live.db"
    with sqlite3.connect(db) as conn:
        conn.execute("create table t (x int)")
        conn.execute("insert into t values (42)")
    out = tmp_path / "backups"
    day = date(2026, 12, 1)
    out.mkdir()
    (out / "swing_edge_20261130.db").write_bytes(b"old plain copy")  # from before compression
    for i in range(9):
        backup_sqlite(f"sqlite:///{db}", out, day + timedelta(days=i), keep=7)
    copies = sorted(p.name for p in out.iterdir())
    assert len(copies) == 7 and copies[-1] == "swing_edge_20261209.db.gz"
    assert not any(n.endswith(".db") or n.endswith(".tmp") for n in copies)  # old plain one pruned
    restored = tmp_path / "restored.db"
    restore_backup(out / copies[-1], restored)
    with sqlite3.connect(restored) as conn:
        assert conn.execute("select x from t").fetchone() == (42,)


def test_backup_rejects_non_file_databases(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        backup_sqlite("sqlite:///:memory:", tmp_path, date(2026, 12, 1))
    with pytest.raises(ConfigError):
        backup_sqlite("postgresql://u@h/db", tmp_path, date(2026, 12, 1))
