"""LLM news analysts: Gemini (cloud, free tier) and Ollama (local). ADR 0006.

Both return the same Pydantic-validated JSON. Enum values and types are strict (bad
output is rejected); over-long text is cut. Errors become `DataSourceError`, so the
caller can fall back to the next analyst or mark the card "AI not run".
"""

import importlib
import json
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from swing_edge.core.errors import ConfigError, DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.ai.news_check import (
    NewsCheck,
    NewsCheckInput,
    RedFlag,
    Verdict,
    build_prompt,
    prompt_hash,
)

MAX_ITEM = 200
MAX_ITEMS = 5
MAX_SUMMARY = 400
RETRIES = 3
BACKOFF_S = (2.0, 6.0)  # waits between attempts (rate limits are common on free tiers)
OLLAMA_TIMEOUT_S = 300.0

log = get_logger(__name__)


class NewsCheckOut(BaseModel):
    """The JSON an analyst must return."""

    model_config = ConfigDict(extra="ignore")

    verdict: Literal["confirm", "caution", "risk_flag"]
    red_flags: list[
        Literal["governance", "regulatory", "pledge", "results", "one_off_spike", "other"]
    ] = Field(default_factory=list)
    evidence_for: list[str] = Field(default_factory=list)
    evidence_against: list[str] = Field(default_factory=list)
    confidence: Annotated[float, Field(ge=0.0, le=1.0)]
    summary: str

    @field_validator("evidence_for", "evidence_against")
    @classmethod
    def _cut_items(cls, items: list[str]) -> list[str]:
        return [str(i)[:MAX_ITEM] for i in items[:MAX_ITEMS]]

    @field_validator("summary")
    @classmethod
    def _cut_summary(cls, text: str) -> str:
        return text[:MAX_SUMMARY]


SCHEMA = NewsCheckOut.model_json_schema()


def parse_answer(raw: str, inp: NewsCheckInput, model: str, key: str) -> NewsCheck:
    """Validate an analyst's raw JSON into a `NewsCheck`. Raises `DataSourceError`."""
    try:
        out = NewsCheckOut.model_validate_json(raw)
    except ValidationError as exc:
        raise DataSourceError(
            f"{model}: invalid answer for {inp.symbol}: {exc.errors()[:2]}"
        ) from exc
    return NewsCheck(
        symbol=inp.symbol,
        as_of=inp.as_of,
        verdict=Verdict(out.verdict),
        red_flags=tuple(RedFlag(f) for f in dict.fromkeys(out.red_flags)),
        evidence_for=tuple(out.evidence_for),
        evidence_against=tuple(out.evidence_against),
        confidence=out.confidence,
        summary=out.summary,
        model=model,
        prompt_hash=key,
    )


def check_key(inp: NewsCheckInput) -> str:
    """Cache key from the facts prompt (the same for every analyst)."""
    return prompt_hash(build_prompt(inp))


def full_prompt(inp: NewsCheckInput) -> str:
    return f"{build_prompt(inp)}\n\nJSON schema:\n{json.dumps(SCHEMA, separators=(',', ':'))}"


def _with_retries(name: str, call: Callable[[], str], sleep: Callable[[float], None]) -> str:
    for attempt in range(RETRIES):
        try:
            return call()
        # Third-party clients raise many error types (HTTP, quota, timeout); all mean "retry".
        except Exception as exc:
            if attempt == RETRIES - 1:
                raise DataSourceError(f"{name}: {type(exc).__name__}: {exc}") from exc
            log.warning("analyst_retry", analyst=name, attempt=attempt + 1, error=str(exc)[:200])
            sleep(BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)])
    raise DataSourceError(f"{name}: no attempts")  # pragma: no cover - loop always returns


class GeminiAnalyst:
    """`NewsAnalyst` on the Gemini API (free tier). Needs the optional `ai` group."""

    def __init__(
        self,
        api_key: str,
        model: str,
        sleep: Callable[[float], None] = time.sleep,
        client: Any = None,  # tests pass a fake; the SDK client is untyped
    ) -> None:
        if client is None:
            try:  # optional `ai` group, loaded by name so CI type checks need not have it
                genai: Any = importlib.import_module("google.genai")
            except ImportError as exc:
                raise ConfigError("google-genai not installed: run `make setup-ai`") from exc
            client = genai.Client(api_key=api_key)
        self.name = f"gemini:{model}"
        self._model = model
        self._client: Any = client
        self._sleep = sleep

    def analyse(self, inp: NewsCheckInput) -> NewsCheck:
        return parse_answer(self.ask(full_prompt(inp), SCHEMA), inp, self.name, check_key(inp))

    def ask(self, prompt: str, schema: dict[str, Any]) -> str:
        """Raw JSON text for `prompt` (JSON mode; the schema is already in the prompt)."""

        def call() -> str:
            resp = self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config={"response_mime_type": "application/json", "temperature": 0.2},
            )
            return str(resp.text)

        return _with_retries(self.name, call, self._sleep)


class OllamaAnalyst:
    """`NewsAnalyst` on a local Ollama server (no data leaves the Mac)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.name = f"ollama:{model}"
        self._url = base_url.rstrip("/") + "/api/chat"
        self._model = model
        self._http = client or httpx.Client(timeout=OLLAMA_TIMEOUT_S)
        self._sleep = sleep

    def analyse(self, inp: NewsCheckInput) -> NewsCheck:
        return parse_answer(self.ask(full_prompt(inp), SCHEMA), inp, self.name, check_key(inp))

    def ask(self, prompt: str, schema: dict[str, Any]) -> str:
        """Raw JSON text for `prompt`, constrained by `schema` (Ollama structured output)."""

        def call() -> str:
            resp = self._http.post(
                self._url,
                json={
                    "model": self._model,
                    "messages": [{"role": "user", "content": prompt}],
                    "format": schema,
                    "stream": False,
                    "think": False,
                    "options": {"temperature": 0.2},
                },
            )
            resp.raise_for_status()
            return str(resp.json()["message"]["content"])

        return _with_retries(self.name, call, self._sleep)
