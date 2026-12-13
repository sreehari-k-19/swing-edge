import json
import sys
from datetime import date
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from swing_edge.core.errors import ConfigError, DataSourceError
from swing_edge.domain.ai.news_check import Headline, NewsCheckInput, RedFlag, Verdict
from swing_edge.infrastructure.ai import news_analysts as na
from swing_edge.infrastructure.ai.news_analysts import (
    MAX_SUMMARY,
    GeminiAnalyst,
    OllamaAnalyst,
    check_key,
    full_prompt,
    parse_answer,
)

INP = NewsCheckInput(
    "ABC",
    date(2026, 12, 31),
    "ABC Ltd",
    3,
    (Headline(date(2026, 12, 20), "Press Release", "Order won", 0.8),),
    (),
)
GOOD = {
    "verdict": "caution",
    "red_flags": ["results", "results"],
    "evidence_for": ["order book up"],
    "evidence_against": ["results next week"],
    "confidence": 0.6,
    "summary": "Results are close; worth a look.",
}


def test_parse_valid_answer_dedupes_flags() -> None:
    c = parse_answer(json.dumps(GOOD), INP, "m", "k")
    assert c.verdict is Verdict.CAUTION and c.red_flags == (RedFlag.RESULTS,)
    assert (c.symbol, c.model, c.prompt_hash) == ("ABC", "m", "k")


def test_parse_cuts_long_text_and_rejects_bad_values() -> None:
    long = GOOD | {"summary": "x" * 1000, "evidence_for": ["y" * 500] * 9}
    c = parse_answer(json.dumps(long), INP, "m", "k")
    assert len(c.summary) == MAX_SUMMARY and len(c.evidence_for) == 5
    for bad in (GOOD | {"verdict": "buy"}, GOOD | {"confidence": 2}, {"verdict": "confirm"}):
        with pytest.raises(DataSourceError):
            parse_answer(json.dumps(bad), INP, "m", "k")
    with pytest.raises(DataSourceError):
        parse_answer("not json", INP, "m", "k")


def test_prompt_carries_schema_and_stable_key() -> None:
    assert '"verdict"' in full_prompt(INP).split("JSON schema:")[1]
    assert check_key(INP) == check_key(INP) and len(check_key(INP)) == 32


def ollama(handler: Any) -> OllamaAnalyst:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OllamaAnalyst("http://127.0.0.1:11434/", "qwen3:8b", client=client, sleep=lambda s: None)


def test_ollama_sends_schema_and_parses() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": json.dumps(GOOD)}})

    c = ollama(handler).analyse(INP)
    assert c.model == "ollama:qwen3:8b" and c.prompt_hash == check_key(INP)
    body = seen[0]
    assert (
        body["model"] == "qwen3:8b"
        and body["stream"] is False
        and body["format"]["type"] == "object"
    )


def test_ollama_retries_then_fails() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503)

    with pytest.raises(DataSourceError, match="ollama"):
        ollama(handler).analyse(INP)
    assert len(calls) == na.RETRIES


def test_gemini_with_fake_client() -> None:
    class Models:
        def __init__(self) -> None:
            self.fail = 1

        def generate_content(self, **kw: Any) -> Any:
            if self.fail:
                self.fail -= 1
                raise RuntimeError("429 quota")
            assert kw["config"]["response_mime_type"] == "application/json"
            return SimpleNamespace(text=json.dumps(GOOD))

    waits: list[float] = []
    g = GeminiAnalyst(
        "key", "gemini-x", sleep=waits.append, client=SimpleNamespace(models=Models())
    )
    c = g.analyse(INP)
    assert c.model == "gemini:gemini-x" and waits == [na.BACKOFF_S[0]]


def test_gemini_without_library_is_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "google", None)
    with pytest.raises(ConfigError, match="make setup-ai"):
        GeminiAnalyst("key", "gemini-x")
