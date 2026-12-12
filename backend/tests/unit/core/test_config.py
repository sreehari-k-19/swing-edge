from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from swing_edge.core.config import PROJECT_ROOT, Settings


def _settings(**overrides: object) -> Settings:
    # _env_file=None: tests must not depend on the developer's .env
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def test_defaults_follow_spec() -> None:
    s = _settings()
    assert s.risk_per_trade == Decimal("0.01")
    assert s.capital == Decimal("10000")
    assert s.env == "dev"


def test_relative_data_dir_resolves_from_repo_root() -> None:
    s = _settings()
    assert s.data_dir == PROJECT_ROOT / "data"
    assert s.database_url == f"sqlite:///{PROJECT_ROOT / 'data' / 'swing_edge.db'}"


def test_absolute_data_dir_kept(tmp_path: Path) -> None:
    assert _settings(data_dir=tmp_path).data_dir == tmp_path


def test_explicit_db_url_wins() -> None:
    assert _settings(db_url="sqlite:///:memory:").database_url == "sqlite:///:memory:"


def test_reads_prefixed_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SWING_CAPITAL", "250000")
    monkeypatch.setenv("SWING_TELEGRAM_BOT_TOKEN", "secret-token")
    s = _settings()
    assert s.capital == Decimal("250000")
    assert s.telegram_bot_token is not None
    assert "secret-token" not in repr(s)  # secrets never print


@pytest.mark.parametrize("risk", ["0", "0.05", "-0.01"])
def test_risk_per_trade_bounds(risk: str) -> None:
    with pytest.raises(ValidationError):
        _settings(risk_per_trade=Decimal(risk))


def test_settings_are_immutable() -> None:
    s = _settings()
    with pytest.raises(ValidationError):
        s.capital = Decimal(1)  # type: ignore[misc]
