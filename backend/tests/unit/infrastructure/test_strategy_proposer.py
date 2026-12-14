import json
from typing import Any

import pytest

from swing_edge.application.use_cases.propose_spec import propose_spec
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.lab.propose import TriedSpec
from swing_edge.domain.lab.spec import Block, Filter, StrategySpec
from swing_edge.infrastructure.ai.strategy_proposer import LlmStrategyProposer, parse_spec

# A recorded answer in the shape models return.
RECORDED = {
    "name": "Calm news momentum",
    "idea": "momentum, avoid bad news and wild stocks",
    "blocks": [
        {"block": "mom_6_1", "weight": 1.0},
        {"block": "news_mood_30d", "weight": 0.3},
        {"block": "vol_60", "weight": -0.4},
    ],
    "filters": ["above_dma200"],
    "top_n": 20,
    "buffer_rank": 30,
    "stop_pct": None,
    "hold_months": 1,
    "size_mode": "equal",
    "comment": "extra keys are ignored",
}


def test_recorded_answer_parses() -> None:
    spec = parse_spec(json.dumps(RECORDED), "m")
    assert spec.name == "Calm news momentum"
    assert [b.block for b in spec.blocks] == [Block.MOM_6_1, Block.NEWS_MOOD_30D, Block.VOL_60]
    assert spec.filters == (Filter.ABOVE_DMA200,)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"blocks": [{"block": "rsi_14", "weight": 1}]}, "invalid spec"),  # not in the catalogue
        ({"blocks": [{"block": "mom_6_1", "weight": 2}]}, "invalid spec"),
        ({"filters": ["only_banks"]}, "invalid spec"),
        ({"top_n": 50}, "breaks a limit"),
        ({"stop_pct": 0.5}, "breaks a limit"),
        ({"group_by": "regime"}, "breaks a limit"),  # grouped but no group weights
        ({"blocks": []}, "breaks a limit"),
    ],
)
def test_bad_answers_rejected(change: dict[str, Any], message: str) -> None:
    with pytest.raises(DataSourceError, match=message):
        parse_spec(json.dumps(RECORDED | change), "m")
    with pytest.raises(DataSourceError, match="invalid spec"):
        parse_spec("not json", "m")


class Llm:
    def __init__(self, name: str, answer: str | None) -> None:
        self.name, self.answer = name, answer

    def ask(self, prompt: str, schema: dict[str, Any]) -> str:
        if self.answer is None:
            raise DataSourceError("down")
        assert "User idea: calm momentum" in prompt and "JSON schema:" in prompt
        return self.answer


def test_fallback_and_none() -> None:
    down = LlmStrategyProposer(Llm("gemini", None))
    ok = LlmStrategyProposer(Llm("ollama:qwen3:8b", json.dumps(RECORDED)))
    found = propose_spec("calm momentum", [down, ok], [TriedSpec("old idea", None)])
    assert found is not None
    assert isinstance(found.spec, StrategySpec) and found.model == "ollama:qwen3:8b"
    assert found.repeat_of is None
    again = propose_spec("calm momentum", [ok], [TriedSpec("Earlier calm", found.spec)])
    assert again is not None and again.repeat_of == "Earlier calm"  # same rules, new name
    assert propose_spec("calm momentum", [down], []) is None
    junk = LlmStrategyProposer(
        Llm("bad", '{"name": "x", "blocks": [{"block": "nope", "weight": 1}]}')
    )
    assert propose_spec("calm momentum", [junk], []) is None
