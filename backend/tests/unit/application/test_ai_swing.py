from collections.abc import Sequence
from decimal import Decimal

import pytest

from swing_edge.application.use_cases.ai_plans import make_plan
from swing_edge.application.use_cases.ai_swing import ask_swing, swing_scorecard
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.models import NIFTY_50
from swing_edge.domain.risk.costs import CostModel
from tests.unit.application.test_ai_picks import pick_stores
from tests.unit.application.test_ai_plans import Planner, Plans
from tests.unit.application.test_paper import DAYS, P


def test_ask_uses_the_latest_loaded_day_and_reuses_the_answer() -> None:
    st, plans, ok = pick_stores(), Plans(), Planner("ollama", True)
    first = ask_swing(st, plans, [ok], P)
    assert first is not None and first.as_of == DAYS[-1] and first.buys[0].symbol == "UP"
    assert ask_swing(st, plans, [ok], P) == first and ok.calls == 1  # same facts, same day


def test_ask_returns_none_when_no_model_answers() -> None:
    assert ask_swing(pick_stores(), Plans(), [Planner("g", False)], P) is None


def test_ask_without_price_data_is_a_typed_error(monkeypatch: pytest.MonkeyPatch) -> None:
    st = pick_stores()
    monkeypatch.setattr(st.prices, "latest_trade_date", lambda: None)
    with pytest.raises(DataSourceError, match="no price data"):
        ask_swing(st, Plans(), [Planner("o", True)], P)


def test_swing_scorecard_ends_the_hold_on_its_day() -> None:
    st, plans = pick_stores(), Plans()
    ask = Planner("ollama", True)
    make_plan(DAYS[-90], st, plans, [ask], P)  # UP: 30%, 2 month hold, asked on any day
    card = swing_scorecard(st, plans, CostModel(), NIFTY_50)
    assert [t.symbol for t in card.trades] == ["UP"]
    assert card.trades[0].reason.value == "hold"  # sold when the 2 months were over
    assert card.total is not None and card.total > 0


class LivePrices:
    def __init__(self, price: str | None, down: bool = False) -> None:
        self.price, self.down = price, down

    def last_prices(self, symbols: Sequence[str]) -> dict[str, Decimal]:
        if self.down:
            raise DataSourceError("upstox down")
        return {s: Decimal(self.price) for s in symbols} if self.price else {}


class Seen(Planner):
    prompts: list[str]

    def plan(self, prompt: str, pool: Sequence[str], n: int):  # type: ignore[no-untyped-def]
        self.prompts = [*getattr(self, "prompts", []), prompt]
        return super().plan(prompt, pool, n)


def test_the_ai_sees_the_live_move_and_a_dead_source_is_not_fatal() -> None:
    st = pick_stores()
    latest = st.prices.latest_trade_date()
    assert latest is not None
    close = st.prices.closes_on(latest)["UP"]
    seen = Seen("ollama", True)
    ask_swing(st, Plans(), [seen], P, LivePrices(str(round(close * 1.02, 2))))
    assert "live today +2% vs last close" in seen.prompts[0]
    quiet = Seen("ollama", True)
    plan = ask_swing(st, Plans(), [quiet], P, LivePrices(None, down=True))
    assert plan is not None and "live today" not in quiet.prompts[0]
    plain = Seen("ollama", True)
    ask_swing(st, Plans(), [plain], P)  # no live source: the old prompt, unchanged
    assert "live today" not in plain.prompts[0]
