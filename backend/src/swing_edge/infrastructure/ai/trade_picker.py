"""AI trade picker on Gemini / Ollama (ADR 0008). Strict: only pool stocks, no prices.

An answer naming a stock outside the pool, a stock twice, or too many stocks is rejected
whole (the caller then tries the next model). Over-long text is cut.
"""

import json
from collections.abc import Sequence
from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from swing_edge.core.errors import DataSourceError
from swing_edge.domain.ai.picks import AiPick, PickAdvice, SizeHint, TimingHint

MAX_ITEM = 200
MAX_ITEMS = 4
MAX_SUMMARY = 300


class _Text(BaseModel):
    @field_validator("reasons_for", "reasons_against", "risks", check_fields=False)
    @classmethod
    def _cut_items(cls, items: list[str]) -> list[str]:
        return [str(i)[:MAX_ITEM] for i in items[:MAX_ITEMS]]


class AdviceOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    timing: Literal["now", "wait"]
    timing_why: str = ""
    size: Literal["normal", "smaller"]
    size_why: str = ""
    stop_idea: str = ""
    hold_idea: str = ""

    @field_validator("timing_why", "size_why", "stop_idea", "hold_idea")
    @classmethod
    def _cut(cls, text: str) -> str:
        return text[:MAX_ITEM]


class PickOut(_Text):
    model_config = ConfigDict(extra="ignore")

    symbol: str
    conviction: Annotated[float, Field(ge=0.0, le=1.0)]
    reasons_for: list[str] = Field(default_factory=list)
    reasons_against: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    summary: str = ""
    advice: AdviceOut | None = None

    @field_validator("symbol")
    @classmethod
    def _upper(cls, s: str) -> str:
        return s.strip().upper()

    @field_validator("summary")
    @classmethod
    def _cut_summary(cls, text: str) -> str:
        return text[:MAX_SUMMARY]


class PicksOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    picks: list[PickOut]


SCHEMA = PicksOut.model_json_schema()


def parse_picks(raw: str, pool: Sequence[str], n: int, model: str) -> tuple[AiPick, ...]:
    """Validate a model's JSON into picks. Raises `DataSourceError`."""
    try:
        out = PicksOut.model_validate_json(raw)
    except ValidationError as exc:
        raise DataSourceError(f"{model}: invalid picks: {exc.errors()[:2]}") from exc
    symbols = [p.symbol for p in out.picks]
    outside = sorted(set(symbols) - set(pool))
    if outside:
        raise DataSourceError(f"{model}: picked stocks outside the pool: {outside}")
    if len(set(symbols)) != len(symbols):
        raise DataSourceError(f"{model}: picked a stock twice: {symbols}")
    if len(symbols) > n:
        raise DataSourceError(f"{model}: picked {len(symbols)} stocks, limit {n}")
    return tuple(
        AiPick(
            p.symbol,
            p.conviction,
            tuple(p.reasons_for),
            tuple(p.reasons_against),
            tuple(p.risks),
            p.summary,
            _advice(p.advice),
        )
        for p in out.picks
    )


def _advice(a: AdviceOut | None) -> PickAdvice | None:
    if a is None:
        return None
    return PickAdvice(
        TimingHint(a.timing), a.timing_why, SizeHint(a.size), a.size_why, a.stop_idea, a.hold_idea
    )


class JsonModel(Protocol):
    name: str

    def ask(self, prompt: str, schema: dict[str, Any]) -> str: ...


class LlmTradePicker:
    """`TradePicker` on any analyst with `ask` (Gemini or Ollama)."""

    def __init__(self, llm: JsonModel) -> None:
        self.name = llm.name
        self._llm = llm

    def pick(self, prompt: str, pool: Sequence[str], n: int) -> tuple[AiPick, ...]:
        full = f"{prompt}\n\nJSON schema:\n{json.dumps(SCHEMA, separators=(',', ':'))}"
        return parse_picks(self._llm.ask(full, SCHEMA), pool, n, self.name)
