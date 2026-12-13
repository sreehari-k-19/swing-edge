from datetime import date

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.ai.news_check import (
    MAX_HEADLINES,
    Headline,
    NewsCheck,
    NewsCheckInput,
    Verdict,
    build_prompt,
    prompt_hash,
)

D = date(2026, 12, 31)


def inp(n: int = 2, events: tuple[tuple[date, str], ...] = ()) -> NewsCheckInput:
    heads = tuple(
        Headline(date(2026, 12, 1 + i), "Press Release", f"filing {i}", 0.5 if i else None)
        for i in range(n)
    )
    return NewsCheckInput("ABC", D, "ABC Ltd", 4, heads, events)


def test_prompt_has_facts_newest_first_and_no_money() -> None:
    p = build_prompt(inp(events=((date(2027, 1, 10), "results"),)))
    assert "Stock: ABC (ABC Ltd)" in p and "Momentum rank among universe stocks: 4" in p
    assert p.index("filing 1") < p.index("filing 0")
    assert "sentiment +0.50" in p and "sentiment n/a" in p
    assert "2027-01-10 results" in p
    for word in ("capital", "quantity of", "₹", "Rs "):
        assert word not in p.split("Stock:")[1]


def test_prompt_caps_headlines_and_marks_empty() -> None:
    p = build_prompt(inp(n=MAX_HEADLINES + 5))
    assert p.count("| Press Release |") == MAX_HEADLINES
    empty = build_prompt(inp(n=0))
    assert "(newest first):\n- none" in empty and "next 30 days:\n- none" in empty


def test_hash_is_stable_and_short() -> None:
    assert prompt_hash("x") == prompt_hash("x") != prompt_hash("y")
    assert len(prompt_hash("x")) == 32


def test_check_validates_confidence() -> None:
    with pytest.raises(InvalidModelError):
        NewsCheck("ABC", D, Verdict.CONFIRM, (), (), (), 1.5, "", "m", "h")
