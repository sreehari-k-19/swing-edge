from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import inspect
from typer.testing import CliRunner

from swing_edge.application.backtest.chance import ChanceHolding, ChanceOrder
from swing_edge.application.use_cases.chance_paper import ChanceBook
from swing_edge.core.config import get_settings
from swing_edge.domain.ai.veto import Veto, VetoList
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.entrypoints.cli import chance as chance_cli
from swing_edge.entrypoints.cli import veto as veto_cli
from swing_edge.entrypoints.cli.main import app
from swing_edge.infrastructure.persistence import migrations
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlChancePaperRepository,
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


def test_chance_paper_account_and_switch_round_trip(db_url: str) -> None:
    repo = SqlChancePaperRepository(make_session_factory(make_engine(db_url)))
    assert repo.account() is None and repo.switches() == []
    repo.open_account(DAY, Decimal(100_000))
    repo.set_enabled(date(2027, 1, 5), False)
    repo.set_enabled(date(2027, 1, 2), True)
    account = repo.account()
    assert account is not None and account.capital == Decimal("100000.00")
    assert repo.switches() == [(date(2027, 1, 2), True), (date(2027, 1, 5), False)]
    repo.open_account(DAY, Decimal(50_000))  # a reset clears the switch log
    assert repo.switches() == []


def test_v3_paper_commands(db_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    assert runner.invoke(app, ["chance", "switch", "on"]).exit_code == 1  # no account yet
    assert runner.invoke(app, ["chance", "paper"]).exit_code == 1
    small = runner.invoke(app, ["chance", "paper-init", "--capital", "100000"])
    assert small.exit_code == 0 and "FAILED its backtest gate" in small.output
    assert "may take no trades" in small.output  # the Rs 1 lakh finding
    big = runner.invoke(app, ["chance", "paper-init", "--capital", "1000000"])
    assert "may take no trades" not in big.output
    assert runner.invoke(app, ["chance", "switch", "maybe"]).exit_code == 1
    off = runner.invoke(app, ["chance", "switch", "off"])
    assert off.exit_code == 0 and "OFF" in off.output
    sessions = make_session_factory(make_engine(db_url))
    assert SqlChancePaperRepository(sessions).switches()[-1][1] is False

    book = ChanceBook(
        DAY,
        Decimal(1_000_000),
        Decimal(900_000),
        Decimal(1_001_000),
        (ChanceHolding("ABC", DAY, Decimal(100), 10, Decimal(90), Decimal(120), 3, Decimal(101)),),
        (ChanceOrder("XYZ", 5, DAY, Decimal(50)),),
        (),
        pd.Series(dtype=float),
        {},
        False,
        3,
    )
    monkeypatch.setattr(chance_cli, "chance_book", lambda *a, **k: book)
    empty = ChanceBook(
        DAY,
        Decimal(100_000),
        Decimal(100_000),
        Decimal(100_000),
        (),
        (),
        (),
        pd.Series(dtype=float),
        {},
        True,
    )
    monkeypatch.setattr(chance_cli, "chance_book", lambda *a, **k: empty)
    assert "No price data since the start yet" in runner.invoke(app, ["chance", "paper"]).output
    monkeypatch.setattr(chance_cli, "chance_book", lambda *a, **k: book)
    shown = runner.invoke(app, ["chance", "paper"])
    assert shown.exit_code == 0
    assert "HOLD ABC x10" in shown.output and "BUY next open XYZ x5" in shown.output
    assert "OFF (new buys blocked; exits still run)" in shown.output
