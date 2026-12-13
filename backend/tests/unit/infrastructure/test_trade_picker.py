import json
from typing import Any

import pytest

from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.ai.trade_picker import (
    MAX_ITEMS,
    MAX_SUMMARY,
    LlmTradePicker,
    parse_picks,
)

POOL = ["ABC", "XYZ", "PQR"]


def answer(*symbols: str, **extra: Any) -> str:
    picks = [
        {
            "symbol": s,
            "conviction": 0.6,
            "reasons_for": ["trend"],
            "reasons_against": ["vol"],
            "risks": ["results"],
            "summary": "ok",
        }
        | extra
        for s in symbols
    ]
    return json.dumps({"picks": picks})


def test_valid_picks_lowercase_symbol_ok() -> None:
    picks = parse_picks(answer("abc", "XYZ"), POOL, 5, "m")
    assert [p.symbol for p in picks] == ["ABC", "XYZ"] and picks[0].risks == ("results",)


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (answer("ABC", "NOPE"), "outside the pool"),
        (answer("ABC", "ABC"), "twice"),
        (answer("ABC", "XYZ", "PQR"), "limit 2"),
        (answer("ABC", conviction=1.5), "invalid picks"),
        ("not json", "invalid picks"),
    ],
)
def test_bad_answers_rejected(raw: str, message: str) -> None:
    with pytest.raises(DataSourceError, match=message):
        parse_picks(raw, POOL, 2, "m")


def test_long_text_cut_and_empty_allowed() -> None:
    raw = answer("ABC", summary="x" * 999, reasons_for=["y" * 999] * 9)
    pick = parse_picks(raw, POOL, 5, "m")[0]
    assert len(pick.summary) == MAX_SUMMARY and len(pick.reasons_for) == MAX_ITEMS
    assert parse_picks(json.dumps({"picks": []}), POOL, 5, "m") == ()


def test_picker_sends_schema() -> None:
    class Llm:
        name = "fake:1"

        def __init__(self) -> None:
            self.prompts: list[str] = []

        def ask(self, prompt: str, schema: dict[str, Any]) -> str:
            self.prompts.append(prompt)
            assert schema["properties"]["picks"]["type"] == "array"
            return answer("PQR")

    llm = Llm()
    picker = LlmTradePicker(llm)
    assert picker.name == "fake:1"
    assert [p.symbol for p in picker.pick("facts", POOL, 5)] == ["PQR"]
    assert llm.prompts[0].startswith("facts\n\nJSON schema:")


def test_advice_is_optional_and_strict() -> None:
    advice = {
        "timing": "wait",
        "timing_why": "results in 4 days",
        "size": "smaller",
        "size_why": "volatile",
        "stop_idea": "x" * 500,
        "hold_idea": "1 month",
    }
    pick = parse_picks(answer("ABC", advice=advice), POOL, 5, "m")[0]
    assert pick.advice is not None and pick.advice.timing.value == "wait"
    assert len(pick.advice.stop_idea) == 200
    assert parse_picks(answer("ABC"), POOL, 5, "m")[0].advice is None
    with pytest.raises(DataSourceError):
        parse_picks(answer("ABC", advice=advice | {"timing": "buy at 432"}), POOL, 5, "m")
