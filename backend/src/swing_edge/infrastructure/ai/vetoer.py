"""AI veto on Gemini / Ollama (ADR 0013). Remove-only, strict, never clipped.

A stock not on the card, a stock twice or more than 5 vetoes rejects the whole answer, so
the caller can try the next model. The model cannot add a stock or set any number.
"""

import json
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.domain.ai.veto import Veto, validate_vetoes
from swing_edge.infrastructure.ai.trade_picker import JsonModel

MAX_REASON = 200


class VetoLineOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    symbol: str
    reason: str = ""

    @field_validator("symbol")
    @classmethod
    def _upper(cls, s: str) -> str:
        return s.strip().upper()

    @field_validator("reason")
    @classmethod
    def _cut(cls, text: str) -> str:
        return text[:MAX_REASON]


class VetoOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    vetoes: list[VetoLineOut] = []


SCHEMA = VetoOut.model_json_schema()


def parse_vetoes(raw: str, card_symbols: Sequence[str], model: str) -> tuple[Veto, ...]:
    """Validate a model's JSON. Raises `DataSourceError` (whole answer rejected)."""
    try:
        out = VetoOut.model_validate_json(raw)
    except ValidationError as exc:
        raise DataSourceError(f"{model}: invalid veto answer: {exc.errors()[:2]}") from exc
    vetoes = tuple(Veto(v.symbol, v.reason) for v in out.vetoes)
    try:
        validate_vetoes(vetoes, card_symbols)
    except InvalidModelError as exc:
        raise DataSourceError(f"{model}: {exc}") from exc
    return vetoes


class LlmVetoer:
    """`Vetoer` on any analyst with `ask` (Gemini or Ollama)."""

    def __init__(self, llm: JsonModel) -> None:
        self.name = llm.name
        self._llm = llm

    def veto(self, prompt: str, card_symbols: Sequence[str]) -> tuple[Veto, ...]:
        full = f"{prompt}\n\nJSON schema:\n{json.dumps(SCHEMA, separators=(',', ':'))}"
        return parse_vetoes(self._llm.ask(full, SCHEMA), card_symbols, self.name)
