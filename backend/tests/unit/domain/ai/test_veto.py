from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.ai.veto import (
    MAX_VETOES,
    Veto,
    VetoList,
    apply_vetoes,
    build_veto_prompt,
    validate_vetoes,
    veto_effect,
    veto_list_text,
    veto_scorecards,
)

D0 = date(2026, 1, 1)
DAYS = [D0 + timedelta(days=i) for i in range(40)]


def test_validate_rejects_unknown_repeated_and_too_many() -> None:
    held = ("A", "B", "C", "D", "E", "F", "G")
    validate_vetoes([Veto("A", "x"), Veto("B", "y")], held)
    with pytest.raises(InvalidModelError, match="not on the card"):
        validate_vetoes([Veto("ZZZ", "x")], held)
    with pytest.raises(InvalidModelError, match="twice"):
        validate_vetoes([Veto("A", "x"), Veto("A", "y")], held)
    with pytest.raises(InvalidModelError, match="at most"):
        validate_vetoes([Veto(s, "r") for s in held[: MAX_VETOES + 1]], held)


def test_apply_vetoes_keeps_order_and_only_removes() -> None:
    assert apply_vetoes(("A", "B", "C"), [Veto("B", "r")]) == ("A", "C")
    assert apply_vetoes(("A", "B"), []) == ("A", "B")


def test_prompt_is_remove_only_and_lists_the_stocks() -> None:
    prompt = build_veto_prompt(D0, "bullish", ["A line", "B line"])
    assert "A line" in prompt and "B line" in prompt
    assert "only remove" in prompt and "never add" in prompt
    assert f"at most {MAX_VETOES}" in prompt


def _panels() -> tuple[pd.DataFrame, pd.DataFrame]:
    idx = pd.Index(DAYS)
    up = 100 * 1.01 ** np.arange(len(DAYS))
    down = 100 * 0.99 ** np.arange(len(DAYS))
    frame = pd.DataFrame({"WIN": up, "LOSE": down}, index=idx)
    return frame, frame


def test_vetoing_the_loser_beats_plain_and_effect_shows_why() -> None:
    opens, closes = _panels()
    lists = [(DAYS[0], ("WIN", "LOSE")), (DAYS[20], ("WIN", "LOSE"))]
    vetoes = {DAYS[0]: frozenset({"LOSE"}), DAYS[20]: frozenset({"LOSE"})}
    plain, vetoed = veto_scorecards(lists, vetoes, opens, closes, DAYS, round_trip_cost=0.0)
    assert vetoed.equity.iloc[-1] > plain.equity.iloc[-1]
    effect = veto_effect(plain.periods, vetoes)
    assert effect.vetoed_count == 2
    assert effect.mean_vetoed is not None and effect.mean_kept is not None
    assert effect.mean_vetoed < 0 < effect.mean_kept


def test_no_vetoes_gives_identical_lanes_and_empty_effect() -> None:
    opens, closes = _panels()
    lists = [(DAYS[0], ("WIN", "LOSE"))]
    plain, vetoed = veto_scorecards(lists, {}, opens, closes, DAYS, round_trip_cost=0.001)
    pd.testing.assert_series_equal(plain.equity, vetoed.equity)
    effect = veto_effect(plain.periods, {})
    assert effect.vetoed_count == 0 and effect.mean_vetoed is None


def test_veto_list_text_says_remove_only_and_untested() -> None:
    both = veto_list_text(VetoList(D0, (Veto("ABC", "fraud probe"),), "m1", "h"))
    assert "UNTESTED" in both and "cannot add a stock" in both and "skip ABC: fraud probe" in both
    none = veto_list_text(VetoList(D0, (), "m1", "h"))
    assert "Nothing skipped" in none
