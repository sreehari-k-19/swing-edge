from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal as D

import pandas as pd
import pytest

from swing_edge.application.ports.repositories import PaperAccount, PaperPosition
from swing_edge.application.use_cases.paper import (
    fill_card,
    gate_c_backtest_config,
    make_card,
    mark_equity,
    paper_report,
    paper_status,
)
from swing_edge.domain.journal.fills import Fill
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, Candle, IndexBar
from swing_edge.domain.portfolio.momentum import MomentumParams
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.domain.risk.costs import CostModel
from tests.fakes import MemoryIndices, MemoryPrices, MemoryUniverse

DAYS = [date(2025, 6, 2) + timedelta(days=i) for i in range(300)]
P = MomentumParams(lookback=40, skip=5, top_n=2, buffer_rank=3)


class Paper:
    def __init__(self, cash: D | None = D(100_000)) -> None:
        self.acct = None if cash is None else PaperAccount(DAYS[0], D(100_000), cash)
        self.pos: dict[str, PaperPosition] = {}
        self.store: dict[date, tuple[RebalanceCard, str]] = {}
        self.equity: dict[date, D] = {}

    def account(self) -> PaperAccount | None:
        return self.acct

    def open_account(self, started_on: date, capital: D) -> None:
        self.acct = PaperAccount(started_on, capital, capital)

    def positions(self) -> dict[str, PaperPosition]:
        return dict(self.pos)

    def save_state(self, cash: D, positions: Sequence[PaperPosition]) -> None:
        assert self.acct is not None
        self.acct = PaperAccount(self.acct.started_on, self.acct.capital, cash)
        self.pos = {p.symbol: p for p in positions}

    def save_card(self, card: RebalanceCard) -> None:
        self.store[card.as_of] = (card, "pending")

    def pending_card(self) -> RebalanceCard | None:
        pending = [c for c, st in self.store.values() if st == "pending"]
        return max(pending, key=lambda c: c.as_of) if pending else None

    def latest_card(self) -> tuple[RebalanceCard, str] | None:
        return self.store[max(self.store)] if self.store else None

    def cards(self) -> list[RebalanceCard]:
        return [c for c, _ in sorted(self.store.values(), key=lambda cs: cs[0].as_of)]

    def record_equity(self, day: date, equity: D, cash: D) -> None:
        self.equity[day] = equity

    def equity_curve(self) -> dict[date, D]:
        return dict(sorted(self.equity.items()))

    def mark_filled(self, as_of: date, filled_on: date) -> None:
        self.store[as_of] = (self.store[as_of][0], "filled")


def stores() -> tuple[MemoryPrices, MemoryUniverse, MemoryIndices]:
    prices = MemoryPrices()
    growth = {"UP": 0.004, "MID": 0.002, "FLAT": 0.0}
    for s, g in growth.items():
        prices.upsert_candles(
            Candle(
                s,
                d,
                100 * (1 + g) ** i,
                100 * (1 + g) ** i,
                100 * (1 + g) ** i,
                100 * (1 + g) ** i,
                1000,
            )
            for i, d in enumerate(DAYS)
        )
    universe = MemoryUniverse()
    universe.replace_range(
        DAYS[0],
        DAYS[-1],
        pd.DataFrame(
            {
                "trade_date": [d for d in DAYS for _ in growth],
                "symbol": list(growth) * len(DAYS),
                "avg_turnover": 3e8,
                "close": 100.0,
            }
        ),
    )
    indices = MemoryIndices()
    indices.upsert_bars(
        [
            IndexBar(NIFTY_50, d, 10_000 + i, 10_000 + i, 10_000 + i, 10_000 + i)
            for i, d in enumerate(DAYS)
        ]
        + [IndexBar(INDIA_VIX, d, 14, 14, 14, 14) for d in DAYS]
    )
    return prices, universe, indices


def test_card_then_fill_then_status() -> None:
    prices, universe, indices = stores()
    paper = Paper()
    day = DAYS[250]
    card = make_card(
        day,
        prices=prices,
        universe=universe,
        indices=indices,
        paper=paper,
        params=P,
        costs=CostModel(),
    )
    assert [c.symbol for c in card.buys] == ["UP", "MID"] and card.regime == "bullish"
    assert (
        fill_card(day, prices=prices, paper=paper, costs=CostModel()) is None
    )  # same day: not yet
    report = fill_card(DAYS[251], prices=prices, paper=paper, costs=CostModel())
    assert report is not None and report.bought == 2 and report.skipped == ()
    assert set(paper.pos) == {"UP", "MID"} and paper.latest_card()[1] == "filled"  # type: ignore[index]
    status = paper_status(paper, prices)  # type: ignore[arg-type]
    assert status is not None and status.equity > 0 and len(status.positions) == 2
    assert status.return_pct > 0  # rising prices after the fill


def test_sells_and_missing_bars() -> None:
    prices, _, _ = stores()
    paper = Paper()
    paper.pos = {"FLAT": PaperPosition("FLAT", 100, DAYS[0], D(100))}
    paper.save_card(
        RebalanceCard(
            DAYS[10],
            "bullish",
            (CardLine("FLAT", 100, D(100)), CardLine("GONE", 5, D(9))),
            (CardLine("GHOST", 5, D(10)),),
            (),
        )
    )
    report = fill_card(DAYS[11], prices=prices, paper=paper, costs=CostModel())
    assert report is not None and report.sold == 1 and report.bought == 0
    assert set(report.skipped) == {"sell GONE", "buy GHOST"} and paper.pos == {}


def test_no_account() -> None:
    prices, universe, indices = stores()
    paper = Paper(cash=None)
    assert fill_card(DAYS[11], prices=prices, paper=paper, costs=CostModel()) is None
    assert paper_status(paper, prices) is None  # type: ignore[arg-type]
    try:
        make_card(
            DAYS[250],
            prices=prices,
            universe=universe,
            indices=indices,
            paper=paper,
            params=P,
            costs=CostModel(),
        )
    except ValueError as exc:
        assert "paper init" in str(exc)


def test_mark_and_report() -> None:
    prices, _, _ = stores()
    paper = Paper()
    paper.pos = {"UP": PaperPosition("UP", 100, DAYS[0], D(100))}
    paper.save_card(RebalanceCard(DAYS[0], "bullish", (), (CardLine("UP", 100, D(100)),), ()))
    assert mark_equity(paper, prices) is not None  # type: ignore[arg-type]
    journal = Journal([Fill(DAYS[1], "UP", "buy", 100, D("100.10"), DAYS[0])])
    flat = pd.Series(dtype=float)
    assert paper_report(paper, journal, flat, flat) is None  # one mark only
    paper.equity = {DAYS[0]: D(100_000), DAYS[60]: D(110_000)}
    curve = pd.Series({DAYS[0]: 1.0, DAYS[60]: 1.12})
    report = paper_report(paper, journal, curve, curve)
    assert report is not None
    assert report.paper_return == pytest.approx(0.10) and report.backtest_return == pytest.approx(
        0.12
    )
    assert report.fills == 1 and report.slippage_bps == pytest.approx(10.0)
    assert {c.name for c in report.checks} == {"months", "return_gap", "slippage_bps"}


class Journal:
    def __init__(self, fills: list[Fill]) -> None:
        self._fills = fills

    def add_fill(self, fill: Fill) -> None:
        self._fills.append(fill)

    def fills(self) -> list[Fill]:
        return list(self._fills)


def test_gate_c_backtest_uses_paper_capital() -> None:
    """Bug: Gate C compared a Rs 1 lakh paper account with a Rs 10 lakh backtest."""
    paper = Paper()
    paper.open_account(DAYS[0], D(100_000))
    assert gate_c_backtest_config(paper).capital == D(100_000)
    assert gate_c_backtest_config(Paper(cash=None)).capital == D(1_000_000)  # no account
