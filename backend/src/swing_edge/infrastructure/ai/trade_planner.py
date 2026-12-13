"""AI full trade plan on Gemini / Ollama (ADR 0009 option C). Strict, never clipped.

Any line outside the limits (weight 5-30%, stop 10-25%, hold 1-3 months, entry
next_open or skip, total at most 100%), a stock outside the pool, or a stock twice
rejects the whole answer, so the caller can try the next model.
"""

import json
from collections.abc import Sequence
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.domain.ai.plan import AiPlan, Entry, PlanLine
from swing_edge.infrastructure.ai.trade_picker import JsonModel

MAX_WHY = 200


class PlanLineOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    symbol: str
    entry: Literal["next_open", "skip"]
    weight: float = 0.0
    stop_pct: float | None = None
    hold_months: int | None = None
    why: str = ""

    @field_validator("symbol")
    @classmethod
    def _upper(cls, s: str) -> str:
        return s.strip().upper()

    @field_validator("why")
    @classmethod
    def _cut(cls, text: str) -> str:
        return text[:MAX_WHY]


class PlanOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    lines: list[PlanLineOut]


SCHEMA = PlanOut.model_json_schema()


def parse_plan(raw: str, pool: Sequence[str], n: int, model: str) -> tuple[PlanLine, ...]:
    """Validate a model's JSON plan. Raises `DataSourceError` (whole answer rejected)."""
    try:
        out = PlanOut.model_validate_json(raw)
    except ValidationError as exc:
        raise DataSourceError(f"{model}: invalid plan: {exc.errors()[:2]}") from exc
    symbols = [line.symbol for line in out.lines]
    outside = sorted(set(symbols) - set(pool))
    if outside:
        raise DataSourceError(f"{model}: plan has stocks outside the pool: {outside}")
    if len(symbols) > n:
        raise DataSourceError(f"{model}: plan has {len(symbols)} stocks, limit {n}")
    try:
        lines = tuple(
            PlanLine(
                line.symbol,
                Entry(line.entry),
                line.weight if line.entry == "next_open" else 0.0,
                line.stop_pct if line.entry == "next_open" else None,
                line.hold_months if line.entry == "next_open" else None,
                line.why,
            )
            for line in out.lines
        )
        AiPlan(date.min, None, lines, model, "check")  # totals and duplicates
    except InvalidModelError as exc:
        raise DataSourceError(f"{model}: plan breaks a limit: {exc}") from exc
    return lines


class LlmTradePlanner:
    """`TradePlanner` on any analyst with `ask` (Gemini or Ollama)."""

    def __init__(self, llm: JsonModel) -> None:
        self.name = llm.name
        self._llm = llm

    def plan(self, prompt: str, pool: Sequence[str], n: int) -> tuple[PlanLine, ...]:
        full = f"{prompt}\n\nJSON schema:\n{json.dumps(SCHEMA, separators=(',', ':'))}"
        return parse_plan(self._llm.ask(full, SCHEMA), pool, n, self.name)
