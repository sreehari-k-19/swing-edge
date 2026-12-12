from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import inspect
from typer.testing import CliRunner

from swing_edge.core.config import get_settings
from swing_edge.entrypoints.cli.main import app
from swing_edge.infrastructure.persistence.db import make_engine

pytestmark = pytest.mark.integration


@pytest.fixture
def db_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    url = f"sqlite:///{tmp_path / 'cli.db'}"
    monkeypatch.setenv("SWING_DB_URL", url)
    get_settings.cache_clear()
    yield url
    get_settings.cache_clear()


def test_db_upgrade_creates_schema(db_url: str) -> None:
    result = CliRunner().invoke(app, ["db", "upgrade"])
    assert result.exit_code == 0, result.output
    assert "prices_daily" in inspect(make_engine(db_url)).get_table_names()


def test_no_args_shows_help() -> None:
    result = CliRunner().invoke(app, [])
    assert "db" in result.output
