import pytest
from pydantic import SecretStr

from swing_edge.core.config import Settings
from swing_edge.core.errors import ConfigError
from swing_edge.entrypoints.jobs import analysts as wiring
from swing_edge.entrypoints.jobs.analysts import build_analysts, build_vetoers


def settings(**kw: object) -> Settings:
    return Settings(_env_file=None, **kw)  # type: ignore[call-arg]


class FakeGemini:
    def __init__(self, key: str, model: str) -> None:
        self.name = f"gemini:{model}"


def test_order_and_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wiring, "GeminiAnalyst", FakeGemini)
    names = [a.name for a in build_analysts(settings(gemini_api_key=SecretStr("k")))]
    assert names == ["gemini:gemini-3.8-flash", "ollama:qwen3:8b"]
    no_key = [a.name for a in build_analysts(settings(gemini_api_key=SecretStr("changeme")))]
    assert no_key == ["ollama:qwen3:8b"]
    assert build_analysts(settings(llm_order="")) == []
    assert [a.name for a in build_analysts(settings(llm_order="ollama, nope"))] == [
        "ollama:qwen3:8b"
    ]


def test_gemini_library_missing_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(key: str, model: str) -> None:
        raise ConfigError("google-genai not installed")

    monkeypatch.setattr(wiring, "GeminiAnalyst", broken)
    out = build_analysts(settings(gemini_api_key=SecretStr("k"), llm_order="gemini"))
    assert out == []


def test_vetoers_follow_the_same_order() -> None:
    assert [v.name for v in build_vetoers(settings(llm_order="ollama"))] == ["ollama:qwen3:8b"]
