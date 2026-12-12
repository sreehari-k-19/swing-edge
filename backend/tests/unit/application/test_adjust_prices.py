from datetime import date, timedelta

from swing_edge.application.use_cases.adjust_prices import adjust_prices
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.adjustment import ActionKind, CorporateAction, FactorSegment
from swing_edge.domain.market.models import Candle
from tests.fakes import MemoryActions, MemoryPrices

EX = date(2024, 10, 28)
BEFORE = EX - timedelta(days=3)


def bar(symbol: str, day: date, open_: float, close: float) -> Candle:
    return Candle(symbol, day, open_, max(open_, close), min(open_, close), close, 1000)


def act(symbol: str, ex: date, source: str, ratio: float = 2.0) -> CorporateAction:
    return CorporateAction(symbol, ex, ActionKind.SPLIT, ratio, source)


class FakeSplits:
    def __init__(self, data: dict[str, list[CorporateAction]], fail: set[str] | None = None):
        self.data = data
        self.fail = fail or set()
        self.asked: list[str] = []

    def splits_for(self, symbol: str) -> list[CorporateAction]:
        self.asked.append(symbol)
        if symbol in self.fail:
            raise DataSourceError("rate limited")
        return self.data.get(symbol, [])


def load() -> MemoryPrices:
    prices = MemoryPrices()
    prices.upsert_candles(
        [
            bar("NSEOK", BEFORE, 2687, 2655.7),  # gap explained by NSE
            bar("NSEOK", EX, 1337, 1334.35),
            bar("YFOK", BEFORE, 100, 100),  # gap explained only by yfinance
            bar("YFOK", EX, 50.5, 50),
            bar("NOBODY", BEFORE, 100, 100),  # gap nobody explains
            bar("NOBODY", EX, 50.5, 50),
            bar("QUIET", BEFORE, 10, 10),  # no gap, NSE has an old action
            bar("QUIET", EX, 10, 10),
        ]
    )
    return prices


def test_priority_fallback_and_review_list() -> None:
    prices, actions = load(), MemoryActions()
    quiet_old = act("QUIET", date(2018, 1, 1), "nse", ratio=5.0)
    yf = FakeSplits(
        {
            "YFOK": [act("YFOK", EX - timedelta(days=1), "yfinance")],
            "NOBODY": [act("NOBODY", date(2010, 1, 1), "yfinance")],  # explains nothing
        }
    )
    report = adjust_prices(prices, actions, [act("NSEOK", EX, "nse"), quiet_old], yf)

    assert yf.asked == ["NOBODY", "YFOK"]  # only symbols with unexplained gaps
    assert actions.actions_for("NSEOK") == [act("NSEOK", EX, "nse")]
    assert actions.actions_for("YFOK") == [act("YFOK", EX - timedelta(days=1), "yfinance")]
    assert actions.actions_for("NOBODY") == []  # unrelated yfinance split not added
    assert actions.actions_for("QUIET") == [quiet_old]
    assert prices.segments["NSEOK"] == [FactorSegment(None, EX, 0.5)]
    assert [s.symbol for s in report.unexplained] == ["NOBODY"]
    assert (report.symbols, report.actions) == (4, 3)


def test_future_ex_date_is_not_applied() -> None:
    prices, actions = load(), MemoryActions()
    announced = act("QUIET", EX + timedelta(days=10), "nse")
    adjust_prices(prices, actions, [announced], FakeSplits({}), only=["QUIET"])
    assert actions.actions_for("QUIET") == []
    assert prices.segments["QUIET"] == []


def test_manual_beats_nse_same_day() -> None:
    prices, actions = load(), MemoryActions()
    manual = act("NSEOK", EX, "manual")
    adjust_prices(prices, actions, [act("NSEOK", EX, "nse"), manual], FakeSplits({}), ["NSEOK"])
    assert actions.actions_for("NSEOK") == [manual]


def test_fallback_failure_is_reported_not_fatal() -> None:
    report = adjust_prices(load(), MemoryActions(), [], FakeSplits({}, fail={"YFOK"}))
    assert report.source_failures == ("YFOK",)
    assert {s.symbol for s in report.unexplained} == {"NSEOK", "YFOK", "NOBODY"}


def test_unknown_symbol_and_progress() -> None:
    prices = MemoryPrices()
    prices.upsert_candles(bar(f"S{i}", EX, 10, 10) for i in range(201))
    report = adjust_prices(
        prices, MemoryActions(), [], FakeSplits({}), only=[*prices.symbols(), "GHOST"]
    )
    assert report.symbols == 202


def test_split_like_gap_is_auto_adjusted() -> None:
    prices = MemoryPrices()
    for i in range(20, 0, -1):
        prices.upsert_candles(
            [Candle("AUTO", EX - timedelta(days=i), 100, 100, 100, 100, 1000, 1e5)]
        )
    for i in range(0, 21):
        prices.upsert_candles([Candle("AUTO", EX + timedelta(days=i), 50, 50, 50, 50, 2000, 1e5)])
    actions = MemoryActions()
    report = adjust_prices(prices, actions, [], FakeSplits({}), ["AUTO"])
    assert report.auto_adjusted == 1 and report.unexplained == ()
    [action] = actions.actions_for("AUTO")
    assert (action.ex_date, action.ratio, action.source) == (EX, 2.0, "auto_gap")
