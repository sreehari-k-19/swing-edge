"""LLM strategy proposer for the lab (ADR 0007 step L7). The model fills a form only.

The answer must name only catalogue blocks, filters and groups, and fit every spec
limit; otherwise it is rejected whole. No generated code is ever executed.
"""

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.domain.lab.spec import StrategySpec, spec_from_dict
from swing_edge.infrastructure.ai.trade_picker import JsonModel

BlockName = Literal[
    "mom_6_1", "mom_12_1", "ret_3m", "dist_high_52w", "dist_dma200",
    "vol_60", "maxdd_6m", "beta_126", "news_mood_30d",
]  # fmt: skip
FilterName = Literal["above_dma200", "vol_below_80pctl", "no_results_10d", "no_pump"]


class BlockOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    block: BlockName
    weight: float = Field(ge=-1.0, le=1.0)


class SpecOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=60)
    idea: str = Field(default="", max_length=500)
    blocks: list[BlockOut] = Field(default_factory=list)
    filters: list[FilterName] = Field(default_factory=list)
    group_by: Literal["none", "vol_bucket", "regime"] = "none"
    group_weights: dict[str, list[BlockOut]] = Field(default_factory=dict)
    top_n: int = 20
    buffer_rank: int = 30
    stop_pct: float | None = None
    hold_months: int = 1
    size_mode: Literal["equal", "inverse_vol"] = "equal"
    market_guard: Literal["none", "breadth", "vix_rising"] = "none"


SCHEMA = SpecOut.model_json_schema()


def parse_spec(raw: str, model: str) -> StrategySpec:
    """Validate a model's JSON into a spec. Raises `DataSourceError`."""
    try:
        out = SpecOut.model_validate_json(raw)
    except ValidationError as exc:
        raise DataSourceError(f"{model}: invalid spec: {exc.errors()[:2]}") from exc
    data: dict[str, Any] = out.model_dump()
    try:
        return spec_from_dict(data)
    except InvalidModelError as exc:
        raise DataSourceError(f"{model}: spec breaks a limit: {exc}") from exc


class LlmStrategyProposer:
    """`StrategyProposer` on any analyst with `ask` (Gemini or Ollama)."""

    def __init__(self, llm: JsonModel) -> None:
        self.name = llm.name
        self._llm = llm

    def propose(self, prompt: str) -> StrategySpec:
        full = f"{prompt}\n\nJSON schema:\n{json.dumps(SCHEMA, separators=(',', ':'))}"
        return parse_spec(self._llm.ask(full, SCHEMA), self.name)
