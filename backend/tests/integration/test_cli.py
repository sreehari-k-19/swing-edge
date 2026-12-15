import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import inspect
from typer.testing import CliRunner

from swing_edge.core.config import get_settings
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.lab.spec import spec_from_dict
from swing_edge.entrypoints.cli import lab as lab_cli
from swing_edge.entrypoints.cli import main as cli_main
from swing_edge.entrypoints.cli.main import app
from swing_edge.entrypoints.jobs import daily as daily_job
from swing_edge.infrastructure.ai.strategy_proposer import LlmStrategyProposer
from swing_edge.infrastructure.market_data import yfinance_fundamentals, yfinance_splits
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


class FakeArchive:
    def __init__(self, payload: bytes, **_kwargs: object) -> None:
        self.payload = payload

    def __enter__(self) -> "FakeArchive":
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def get(self, url: str) -> bytes | None:
        if "corporateActions" in url or "board-meetings" in url or "reportGSM" in url:
            return b"[]"
        if "reportASM" in url:
            return b"{}"
        if "fiidiiTradeReact" in url:
            return b"[]"
        return self.payload if "cm05JUL2024" in url else None


def test_load_prices_then_adjust(
    db_url: str,
    tmp_path: Path,
    old_bhavcopy_zip: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SWING_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    monkeypatch.setattr(cli_main, "ArchiveClient", lambda **kw: FakeArchive(old_bhavcopy_zip, **kw))
    monkeypatch.setattr(yfinance_splits, "fetch_yfinance_splits", lambda _symbol: {})
    runner = CliRunner()
    assert runner.invoke(app, ["db", "upgrade"]).exit_code == 0

    loaded = runner.invoke(
        app, ["data", "load", "--what", "prices", "--start", "2024-07-04", "--end", "2024-07-06"]
    )
    assert loaded.exit_code == 0, loaded.output

    syms = runner.invoke(app, ["data", "symbols"])
    assert "3 symbols saved, 0 are not company shares" in syms.output  # INFY, RELIANCE, BADCO

    built = runner.invoke(app, ["data", "universe", "--start", "2024-07-01", "--end", "2024-07-06"])
    assert built.exit_code == 0, built.output
    assert "1 days" not in built.output  # only one market day: warm-up never completes
    assert "0 days" in built.output

    summary = runner.invoke(
        app, ["data", "validate", "--start", "2024-07-01", "--end", "2024-07-06"]
    )
    assert "1 days" in summary.output
    assert (tmp_path / "data" / "review" / "validation_20240701_20240706.csv").exists()
    one = runner.invoke(app, ["data", "validate", "--day", "2024-07-05", "--no-backup"])
    assert one.exit_code == 1  # no index data and stale -> blocking
    assert "BLOCKING missing_index" in one.output

    surv = runner.invoke(app, ["data", "surveillance"])
    assert "0 surveillance entries saved" in surv.output

    loaded_events = runner.invoke(app, ["data", "events", "--from-year", "2026"])
    assert loaded_events.exit_code == 0, loaded_events.output
    assert "0 events for 1 years" in loaded_events.output

    monkeypatch.setattr(
        yfinance_fundamentals, "fetch_yfinance_info", lambda _s: {"returnOnEquity": 0.2}
    )
    funda = runner.invoke(app, ["data", "fundamentals", "--symbol", "INFY"])
    assert "1 snapshots saved" in funda.output
    none = runner.invoke(app, ["data", "fundamentals"])  # universe empty for the latest day
    assert none.exit_code == 1

    adjusted = runner.invoke(app, ["data", "adjust"])
    assert adjusted.exit_code == 0, adjusted.output
    assert "2 symbols, 0 actions applied" in adjusted.output
    assert (tmp_path / "data" / "manual" / "corp_actions.csv").exists()
    assert (tmp_path / "data" / "review" / "corp_action_suspects.csv").exists()


def test_load_prices_reports_failures(
    db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Failing(FakeArchive):
        def get(self, url: str) -> bytes | None:
            raise DataSourceError("HTTP 403")

    monkeypatch.setenv("SWING_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    monkeypatch.setattr(cli_main, "ArchiveClient", lambda **kw: Failing(b"", **kw))
    runner = CliRunner()
    runner.invoke(app, ["db", "upgrade"])
    result = runner.invoke(app, ["data", "load", "--start", "2024-07-04", "--end", "2024-07-04"])
    assert result.exit_code == 1
    assert "prices: 1 day(s) failed" in result.output
    assert "fno_ban: 1 day(s) failed" in result.output
    assert "delivery: 1 day(s) failed" in result.output


def test_validate_without_data(
    db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SWING_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    runner = CliRunner()
    runner.invoke(app, ["db", "upgrade"])
    result = runner.invoke(app, ["data", "validate"])
    assert result.exit_code == 1
    assert "No price data" in result.output


def test_signals_regime_without_data(
    db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SWING_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    runner = CliRunner()
    runner.invoke(app, ["db", "upgrade"])
    result = runner.invoke(
        app, ["signals", "regime", "--start", "2024-01-01", "--end", "2024-01-31"]
    )
    assert result.exit_code == 0, result.output
    assert "Latest no data" in result.output
    assert (tmp_path / "data" / "review" / "regime_history.csv").read_text() == "date,regime\n"


def test_backfill_indices_cli(db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Source:
        def bars_between(self, index_name: str, start: object, end: object) -> list[object]:
            raise DataSourceError("yahoo down")

    monkeypatch.setenv("SWING_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    monkeypatch.setattr(cli_main, "YFinanceIndexSource", Source)
    runner = CliRunner()
    runner.invoke(app, ["db", "upgrade"])
    empty = runner.invoke(
        app, ["data", "backfill-indices", "--start", "2015-01-01", "--end", "2015-01-31"]
    )
    assert empty.exit_code == 0, empty.output
    assert "NIFTY 50: filled 0, still missing 0" in empty.output


def test_backtest_run_cli(db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SWING_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    runner = CliRunner()
    runner.invoke(app, ["db", "upgrade"])
    result = runner.invoke(app, ["backtest", "run", "--start", "2024-01-01", "--end", "2024-01-31"])
    assert result.exit_code == 0, result.output
    assert "ALL: trades    0" in result.output
    assert "FAIL trades" in result.output
    review = tmp_path / "data" / "review"
    assert (review / "backtest_trades.csv").read_text().startswith("symbol,signal_date")
    assert (review / "backtest_equity.csv").exists()
    wf = runner.invoke(
        app, ["backtest", "walk-forward", "--start", "2024-01-01", "--end", "2024-01-31"]
    )
    assert wf.exit_code == 0, wf.output
    assert "Variants tried: 8" in wf.output
    st = runner.invoke(
        app, ["backtest", "stability", "--start", "2024-01-01", "--end", "2024-01-31"]
    )
    assert st.exit_code == 0 and "(rsi_low +20%)" in st.output


def test_daily_chain_offline(db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SWING_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    monkeypatch.setattr(daily_job, "ArchiveClient", lambda **kw: FakeArchive(b"", **kw))
    runner = CliRunner()
    runner.invoke(app, ["db", "upgrade"])
    result = runner.invoke(app, ["daily"])
    assert result.exit_code == 1  # no price data: validate blocks
    assert "BLOCKED  validate" in result.output
    assert "SKIPPED  flows" in result.output
    assert "SKIPPED  paper_fill" in result.output
    assert "SKIPPED  paper_mark" in result.output
    assert "SKIPPED  alerts" in result.output
    assert "SKIPPED  fundamentals" in result.output
    assert "SKIPPED  news" in result.output
    assert "SKIPPED  sentiment" in result.output
    assert "SKIPPED  news_check" in result.output
    assert "SKIPPED  card_reasons" in result.output
    assert "SKIPPED  ai_picks" in result.output
    assert "SKIPPED  ai_plan" in result.output
    assert "SKIPPED  ai_veto" in result.output
    assert "Telegram not configured" in result.output
    assert "Backup: swing_edge_" in result.output
    one = runner.invoke(app, ["backup"])
    assert one.exit_code == 0 and "Backup written" in one.output and ".db.gz" in one.output
    packed = next((tmp_path / "data" / "backups").glob("*.db.gz"))
    restored = runner.invoke(app, ["restore", str(packed), str(tmp_path / "back.db")])
    assert restored.exit_code == 0 and (tmp_path / "back.db").exists()
    again = runner.invoke(app, ["restore", str(packed), str(tmp_path / "back.db")])
    assert again.exit_code == 1 and "exists" in again.output
    assert "OK       load" in result.output
    log = runner.invoke(app, ["jobs", "--limit", "20"])
    assert "daily:validate" in log.output


def test_notify_paths(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    sent: list[str] = []

    class Good:
        def __init__(self, token: str, chat: str) -> None:
            pass

        def send(self, text: str) -> None:
            sent.append(text)

    class Bad(Good):
        def send(self, text: str) -> None:
            raise DataSourceError("telegram returned HTTP 401")

    settings = get_settings().model_copy(
        update={"telegram_bot_token": SecretStr("t"), "telegram_chat_id": "1"}
    )
    monkeypatch.setattr(cli_main, "TelegramNotifier", Good)
    cli_main._notify(settings, "hello")
    assert sent == ["hello"]
    monkeypatch.setattr(cli_main, "TelegramNotifier", Bad)
    cli_main._notify(settings, "hello")
    assert "Telegram alert failed" in capsys.readouterr().err


def test_paper_commands(db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SWING_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    runner = CliRunner()
    runner.invoke(app, ["db", "upgrade"])
    assert runner.invoke(app, ["paper", "status"]).exit_code == 1
    assert "No card yet" in runner.invoke(app, ["paper", "card"]).output
    assert runner.invoke(app, ["paper", "card", "--make"]).exit_code == 1
    opened = runner.invoke(app, ["paper", "init", "--capital", "500000"])
    assert "Rs 500,000" in opened.output
    added = runner.invoke(
        app, ["journal", "add", "2026-12-01", "abc", "BUY", "10", "100.5", "--card", "2026-11-30"]
    )
    assert added.exit_code == 0 and "buy ABC x10" in added.output
    assert "card 2026-11-30" in runner.invoke(app, ["journal", "list"]).output
    assert runner.invoke(app, ["paper", "report"]).exit_code == 1  # no equity marks yet
    assert "No card yet" in runner.invoke(app, ["ai", "check-card"]).output
    assert "No AI pick list yet" in runner.invoke(app, ["ai", "picks"]).output
    assert "No AI pick lists to score" in runner.invoke(app, ["ai", "picks", "--score"]).output
    assert "No AI full plan yet" in runner.invoke(app, ["ai", "plan"]).output
    assert "No AI full plans to score" in runner.invoke(app, ["ai", "plan", "--score"]).output
    quiet = runner.invoke(app, ["morning"])
    assert quiet.exit_code == 0 and "No pending card" in quiet.output


def test_lab_commands_offline(db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SWING_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    runner = CliRunner()
    runner.invoke(app, ["db", "upgrade"])
    example = runner.invoke(app, ["lab", "example"])
    assert example.exit_code == 0
    assert spec_from_dict(json.loads(example.output)).name == "Calm momentum"
    assert "No lab trials yet" in runner.invoke(app, ["lab", "trials"]).output
    bad = tmp_path / "bad.json"
    bad.write_text('{"name": "x", "blocks": [{"block": "nope", "weight": 1}]}')
    result = runner.invoke(app, ["lab", "run", str(bad)])
    assert result.exit_code == 1 and "Bad spec file" in result.output
    good = tmp_path / "good.json"
    good.write_text(example.output)
    nodata = runner.invoke(app, ["lab", "run", str(good)])
    assert nodata.exit_code == 1 and "No price data" in nodata.output


def test_lab_propose(db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SWING_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    runner = CliRunner()
    runner.invoke(app, ["db", "upgrade"])
    monkeypatch.setattr(lab_cli, "build_proposers", lambda settings: [])
    none = runner.invoke(app, ["lab", "propose", "calm momentum"])
    assert none.exit_code == 1 and "No AI model configured" in none.output

    class Down:
        name = "ollama:x"

        def ask(self, prompt: str, schema: dict) -> str:  # type: ignore[type-arg]
            raise DataSourceError("connection refused")

    monkeypatch.setattr(lab_cli, "build_proposers", lambda settings: [LlmStrategyProposer(Down())])
    down = runner.invoke(app, ["lab", "propose", "calm momentum"])
    assert down.exit_code == 1 and "The manual path still works" in down.output

    class Up(Down):
        def ask(self, prompt: str, schema: dict) -> str:  # type: ignore[type-arg]
            return json.dumps({"name": "Calm", "blocks": [{"block": "mom_6_1", "weight": 1.0}]})

    monkeypatch.setattr(lab_cli, "build_proposers", lambda settings: [LlmStrategyProposer(Up())])
    ok = runner.invoke(app, ["lab", "propose", "calm momentum"])
    assert ok.exit_code == 0 and "Proposed by ollama:x" in ok.output
    saved = next((tmp_path / "data" / "lab" / "specs").glob("*.json"))
    assert json.loads(saved.read_text())["proposed_by"] == "ollama:x"
