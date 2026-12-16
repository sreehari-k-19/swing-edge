from collections.abc import Sequence
from dataclasses import replace
from datetime import date

import pytest

from swing_edge.application.use_cases.ai_picks import (
    PickStores,
    make_pick_list,
    pick_facts,
    pick_scorecard,
    round_trip_rate,
)
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.ai.picks import AiPick, AiPickList
from swing_edge.domain.market.models import NIFTY_50
from swing_edge.domain.risk.costs import CostModel
from tests.fakes import MemoryEvents
from tests.unit.application.test_paper import DAYS, P, stores


class News:
    def news_for(self, symbols, start, end):  # type: ignore[no-untyped-def]
        return []


class Lists:
    def __init__(self) -> None:
        self.rows: dict[date, AiPickList] = {}

    def save(self, picks: AiPickList) -> None:
        self.rows[picks.as_of] = picks

    def get(self, as_of: date) -> AiPickList | None:
        return self.rows.get(as_of)

    def all(self) -> list[AiPickList]:
        return [self.rows[d] for d in sorted(self.rows)]


class Picker:
    def __init__(self, name: str, picks: Sequence[str] | None) -> None:
        self.name, self.symbols, self.calls = name, picks, 0
        self.prompts: list[str] = []

    def pick(self, prompt: str, pool: Sequence[str], n: int) -> tuple[AiPick, ...]:
        self.calls += 1
        self.prompts.append(prompt)
        if self.symbols is None:
            raise DataSourceError("down")
        assert set(self.symbols) <= set(pool)
        return tuple(AiPick(s, 0.7, ("trend",), (), (), "ok") for s in self.symbols)


def pick_stores() -> PickStores:
    prices, universe, indices = stores()
    return PickStores(prices, universe, indices, News(), MemoryEvents([]), Lists())  # type: ignore[arg-type]


def test_facts_for_the_pool() -> None:
    facts = pick_facts(DAYS[-1], pick_stores(), P)
    assert [f.symbol for f in facts] == ["UP", "MID", "FLAT"]
    up = facts[0]
    assert up.rank == 1 and up.ret_3m is not None and up.ret_3m > 0
    assert up.below_high == pytest.approx(0.0, abs=1e-9) and up.filings_90d == 0


def test_fallback_save_and_reuse() -> None:
    st = pick_stores()
    down, ollama = Picker("gemini", None), Picker("ollama", ["UP"])
    first = make_pick_list(DAYS[-1], st, [down, ollama], P)
    assert first is not None and first.model == "ollama" and first.regime == "bullish"
    assert "UP | rank 1" in ollama.prompts[0]
    again = make_pick_list(DAYS[-1], st, [down, ollama], P)
    assert again == first and ollama.calls == 1  # same facts: not asked twice
    assert make_pick_list(DAYS[-2], pick_stores(), [Picker("g", None)], P) is None


def test_scorecard_from_saved_lists() -> None:
    st = pick_stores()
    for day in (DAYS[-80], DAYS[-8]):  # the second list is younger than the 3 week hold
        make_pick_list(day, st, [Picker("ollama", ["UP", "MID"])], P)
    card = pick_scorecard(st, CostModel(), NIFTY_50)
    assert len(card.periods) == 2 and card.periods[-1].is_open
    assert card.periods[0].legs[0].reason in {"hold", "target", "stop"}  # sold on the fixed rule
    assert card.periods[0].ret > 0  # rising stocks beat costs
    assert card.equity.iloc[-1] > 1 and card.benchmark.iloc[0] == 1.0
    assert 0.002 < round_trip_rate(CostModel()) < 0.006
    empty = pick_scorecard(pick_stores(), CostModel(), NIFTY_50)
    assert empty.periods == () and empty.equity.empty


class Surveillance:
    def __init__(self, symbols: set[str] | None) -> None:
        self.symbols = symbols

    def symbols_on(self, day: date) -> set[str] | None:
        return self.symbols


def test_pool_skips_surveillance_stocks() -> None:
    st = replace(pick_stores(), surveillance=Surveillance({"UP"}))
    assert [f.symbol for f in pick_facts(DAYS[-1], st, P)] == ["MID", "FLAT"]
    unknown = replace(pick_stores(), surveillance=Surveillance(None))  # no snapshot: skip nothing
    assert [f.symbol for f in pick_facts(DAYS[-1], unknown, P)] == ["UP", "MID", "FLAT"]
