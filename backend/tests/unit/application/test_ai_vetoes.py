from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from swing_edge.application.use_cases.ai_vetoes import make_vetoes, veto_scorecard
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.ai.veto import Veto, VetoList
from swing_edge.domain.market.models import NIFTY_50
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.domain.risk.costs import CostModel
from tests.unit.application.test_ai_picks import pick_stores
from tests.unit.application.test_paper import DAYS, P


class Vetoes:
    def __init__(self) -> None:
        self.rows: dict[date, VetoList] = {}

    def save(self, vetoes: VetoList) -> None:
        self.rows[vetoes.as_of] = vetoes

    def get(self, as_of: date) -> VetoList | None:
        return self.rows.get(as_of)

    def all(self) -> list[VetoList]:
        return [self.rows[d] for d in sorted(self.rows)]


class Vetoer:
    def __init__(self, name: str, answer: tuple[Veto, ...] | None) -> None:
        self.name, self.answer, self.calls, self.prompts = name, answer, 0, []

    def veto(self, prompt: str, card_symbols: Sequence[str]) -> tuple[Veto, ...]:
        self.calls += 1
        self.prompts.append(prompt)
        if self.answer is None:
            raise DataSourceError("down")
        return self.answer


def card(day: date) -> RebalanceCard:
    return RebalanceCard(day, "bullish", (), (CardLine("UP", 5, Decimal(100)),), ("FLAT", "GONE"))


def test_make_vetoes_fallback_reuse_and_only_card_stocks_in_the_prompt() -> None:
    st, repo = pick_stores(), Vetoes()
    down, ok = Vetoer("gemini", None), Vetoer("ollama", (Veto("FLAT", "weak"),))
    first = make_vetoes(card(DAYS[-1]), st, repo, [down, ok], P)
    assert first is not None and first.model == "ollama" and first.vetoes[0].symbol == "FLAT"
    assert "UP | rank 1" in ok.prompts[0] and "FLAT | rank" in ok.prompts[0]
    assert "MID | rank" not in ok.prompts[0]  # not on the card: cannot be vetoed
    assert make_vetoes(card(DAYS[-1]), st, repo, [down, ok], P) == first and ok.calls == 1
    assert make_vetoes(card(DAYS[-2]), pick_stores(), Vetoes(), [Vetoer("g", None)], P) is None


def test_no_card_stock_with_facts_gives_none() -> None:
    nothing = RebalanceCard(DAYS[-1], "bullish", (), (CardLine("GHOST", 1, Decimal(1)),), ())
    assert make_vetoes(nothing, pick_stores(), Vetoes(), [Vetoer("o", ())], P) is None


def test_scorecard_vetoing_the_laggard_helps_and_unanswered_cards_are_left_out() -> None:
    st, repo = pick_stores(), Vetoes()
    cards = [card(DAYS[-120]), card(DAYS[-80]), card(DAYS[-40])]
    repo.save(VetoList(DAYS[-120], (Veto("FLAT", "flat"),), "m", "h1"))
    repo.save(VetoList(DAYS[-80], (Veto("FLAT", "flat"),), "m", "h2"))  # DAYS[-40]: not asked
    score = veto_scorecard(cards, repo, st, CostModel(), NIFTY_50)
    assert [p.as_of for p in score.plain.periods] == [DAYS[-120], DAYS[-80]]
    assert score.vetoed.equity.iloc[-1] > score.plain.equity.iloc[-1]  # FLAT never rises
    assert score.effect.vetoed_count == 2
    assert score.effect.mean_vetoed is not None and score.effect.mean_kept is not None
    assert score.effect.mean_vetoed < score.effect.mean_kept
    assert score.first_fill is not None and not score.benchmark.empty


def test_scorecard_empty_without_answers() -> None:
    score = veto_scorecard([card(DAYS[-5])], Vetoes(), pick_stores(), CostModel(), NIFTY_50)
    assert score.plain.periods == () and score.first_fill is None and score.effect.vetoed_count == 0
