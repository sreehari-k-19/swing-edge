from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import inspect
from typer.testing import CliRunner

from swing_edge.core.config import get_settings
from swing_edge.domain.ai.veto import Veto, VetoList
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.entrypoints.cli import veto as veto_cli
from swing_edge.entrypoints.cli.main import app
from swing_edge.infrastructure.persistence import migrations
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlPaperRepository,
    SqlVetoRepository,
)

pytestmark = pytest.mark.integration
DAY = date(2026, 12, 31)


@pytest.fixture
def db_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    url = f"sqlite:///{tmp_path / 'veto.db'}"
    monkeypatch.setenv("SWING_DB_URL", url)
    get_settings.cache_clear()
    migrations.upgrade(url)
    yield url
    get_settings.cache_clear()


def test_migration_creates_the_table_and_repository_round_trips(db_url: str) -> None:
    assert "ai_vetoes" in inspect(make_engine(db_url)).get_table_names()
    repo = SqlVetoRepository(make_session_factory(make_engine(db_url)))
    first = VetoList(DAY, (Veto("ABC", "spike"),), "ollama", "h1")
    repo.save(first)
    assert repo.get(DAY) == first and repo.get(date(2026, 1, 1)) is None
    second = VetoList(DAY, (), "gemini", "h2")  # a re-run replaces the day's list
    repo.save(second)
    assert repo.all() == [second]


def test_show_and_score_with_nothing_saved(db_url: str) -> None:
    runner = CliRunner()
    shown = runner.invoke(app, ["ai", "veto"])
    assert shown.exit_code == 0 and "No AI veto yet" in shown.output
    scored = runner.invoke(app, ["ai", "veto", "--score"])
    assert scored.exit_code == 0 and "No AI vetoes to score yet" in scored.output


def test_make_needs_a_card_and_a_model(db_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(veto_cli, "build_vetoers", lambda settings: [])
    result = CliRunner().invoke(app, ["ai", "veto", "--make"])
    assert result.exit_code == 1 and "Need a rebalance card" in result.output


def test_make_prints_the_remove_only_list(db_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sessions = make_session_factory(make_engine(db_url))
    SqlPaperRepository(sessions).save_card(
        RebalanceCard(DAY, "bullish", (), (CardLine("ABC", 5, Decimal(10)),), ())
    )
    monkeypatch.setattr(veto_cli, "build_vetoers", lambda settings: [object()])
    answer = VetoList(DAY, (Veto("ABC", "results due"),), "ollama", "h")
    monkeypatch.setattr(veto_cli, "make_vetoes", lambda *args, **kw: answer)
    result = CliRunner().invoke(app, ["ai", "veto", "--make"])
    assert result.exit_code == 0 and "skip ABC: results due" in result.output
    assert "cannot add a stock" in result.output
    monkeypatch.setattr(veto_cli, "make_vetoes", lambda *args, **kw: None)
    failed = CliRunner().invoke(app, ["ai", "veto", "--make"])
    assert failed.exit_code == 1 and "AI not run" in failed.output
    monkeypatch.setattr(
        veto_cli, "make_vetoes", lambda *args, **kw: VetoList(DAY, (), "ollama", "h")
    )
    empty = CliRunner().invoke(app, ["ai", "veto", "--make"])
    assert "Nothing skipped" in empty.output
