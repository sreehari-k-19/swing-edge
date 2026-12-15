import json
from typing import Any

import pytest

from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.ai.vetoer import LlmVetoer, parse_vetoes

CARD = ["ABC", "XYZ", "PQR", "LMN", "AAA", "BBB", "CCC"]


def raw(*items: dict[str, Any]) -> str:
    return json.dumps({"vetoes": list(items)})


def test_valid_vetoes_and_an_empty_answer() -> None:
    got = parse_vetoes(raw({"symbol": "abc", "reason": "results tomorrow"}), CARD, "m")
    assert [(v.symbol, v.reason) for v in got] == [("ABC", "results tomorrow")]
    assert parse_vetoes(raw(), CARD, "m") == ()  # skipping none is allowed
    assert parse_vetoes("{}", CARD, "m") == ()


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (raw({"symbol": "NOPE", "reason": "x"}), "not on the card"),
        (raw({"symbol": "ABC"}, {"symbol": "ABC"}), "twice"),
        (raw(*({"symbol": s} for s in CARD[:6])), "at most"),
        ("not json", "invalid veto answer"),
    ],
)
def test_rule_breaks_reject_the_whole_answer(answer: str, message: str) -> None:
    with pytest.raises(DataSourceError, match=message):
        parse_vetoes(answer, CARD, "m")


class FakeLlm:
    name = "fake"

    def __init__(self, answer: str) -> None:
        self.answer, self.prompts = answer, []

    def ask(self, prompt: str, schema: dict[str, Any]) -> str:
        self.prompts.append(prompt)
        return self.answer


def test_vetoer_sends_the_schema_and_parses() -> None:
    llm = FakeLlm(raw({"symbol": "XYZ", "reason": "spike"}))
    vetoer = LlmVetoer(llm)  # type: ignore[arg-type]
    got = vetoer.veto("task", CARD)
    assert vetoer.name == "fake" and [v.symbol for v in got] == ["XYZ"]
    assert "JSON schema" in llm.prompts[0]
