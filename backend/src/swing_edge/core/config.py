"""Application settings, read from `SWING_*` environment variables and the repo `.env` file."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# core/ -> swing_edge/ -> src/ -> backend/ -> repo root
PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    """All runtime settings. Immutable once loaded."""

    model_config = SettingsConfigDict(
        env_prefix="SWING_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    env: Literal["dev", "test", "prod"] = "dev"
    data_dir: Path = Field(default=Path("data"), validate_default=True)
    db_url: str | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True

    # spec: risk engine. 1% per trade; hard cap of 2% guards against typos.
    capital: Decimal = Field(default=Decimal("10000"), gt=0)
    risk_per_trade: Decimal = Field(default=Decimal("0.01"), gt=0, le=Decimal("0.02"))

    # Real-money budget for the dashboard's Real view (budget bar, cash). None = not shown.
    real_budget: Decimal | None = Field(default=None, gt=0)

    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None
    finbert_model: str = "ProsusAI/finbert"  # ADR 0006: local sentiment model

    # ADR 0006: news check analysts, tried in this order ("" = none)
    llm_order: str = "gemini,ollama"
    gemini_api_key: SecretStr | None = None
    # pinned: API v1 has no "-latest" alias; a fixed model keeps verdicts comparable
    gemini_model: str = "gemini-3.8-flash"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:8b"
    broker_api_key: SecretStr | None = None
    # ADR 0010: Upstox Analytics Token (1 year, read-only GET APIs, no daily login)
    upstox_analytics_token: SecretStr | None = None
    # ADR 0015: live paper watch while the server runs (needs the Upstox token)
    live_watch: bool = True
    live_poll_seconds: int = 10

    @field_validator("data_dir")
    @classmethod
    def _resolve_data_dir(cls, value: Path) -> Path:
        """Relative paths are taken from the repo root, not the shell's working directory."""
        return value if value.is_absolute() else PROJECT_ROOT / value

    @property
    def database_url(self) -> str:
        """Explicit `SWING_DB_URL`, else a SQLite file inside `data_dir`."""
        return self.db_url or f"sqlite:///{self.data_dir / 'swing_edge.db'}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings once per process."""
    return Settings()
