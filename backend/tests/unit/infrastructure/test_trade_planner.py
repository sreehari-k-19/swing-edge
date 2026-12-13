import json
from typing import Any

import pytest

from swing_edge.core.errors import DataSourceError
from swing_edge.domain.ai.plan import Entry
from swing_edge.infrastructure.ai.trade_planner import LlmTradePlanner, parse_plan

POOL = ["ABC", "XYZ", "PQR", "LMN"]


def line(symbol: str, **kw: Any) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "entry": "next_open",
        "weight": 0.25,
        "stop_pct": 0.15,
        "hold_months": 2,
        "why": "trend",
    } | kw


def raw(*lines: dict[str, Any]) -> str:
    return json.dumps({"lines": list(lines)})


def test_valid_plan_with_a_skip() -> None:
    lines = parse_plan(
        raw(line("abc"), {"symbol": "XYZ", "entry": "skip", "weight": 0.3, "why": "results"}),
        POOL,
        5,
        "m",
    )
    assert lines[0].symbol == "ABC" and lines[0].hold_months == 2
    assert lines[1].entry is Entry.SKIP and lines[1].weight == 0.0  # a skip carries no money


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (raw(line("ABC", weight=0.35)), "breaks a limit"),
        (raw(line("ABC", stop_pct=0.05)), "breaks a limit"),
        (raw(line("ABC", stop_pct=None)), "breaks a limit"),
        (raw(line("ABC", hold_months=6)), "breaks a limit"),
        (raw(*(line(s, weight=0.3) for s in POOL)), "breaks a limit"),  # 120%
        (raw(line("ABC"), line("ABC")), "breaks a limit"),
        (raw(line("NOPE")), "outside the pool"),
        (raw(line("ABC", entry="limit_432")), "invalid plan"),
        (raw(*(line(s, weight=0.1) for s in POOL)), "limit 3"),
        ("not json", "invalid plan"),
    ],
)
def test_rejected_whole(answer: str, message: str) -> None:
    with pytest.raises(DataSourceError, match=message):
        parse_plan(answer, POOL, 3 if "limit 3" in message else 5, "m")


def test_planner_sends_schema() -> None:
    class Llm:
        name = "fake:1"

        def ask(self, prompt: str, schema: dict[str, Any]) -> str:
            assert prompt.startswith("facts\n\nJSON schema:") and "lines" in schema["properties"]
            return raw(line("PQR"))

    assert [x.symbol for x in LlmTradePlanner(Llm()).plan("facts", POOL, 5)] == ["PQR"]
