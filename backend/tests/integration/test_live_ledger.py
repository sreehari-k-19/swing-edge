from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

from swing_edge.domain.live.book import LiveFill
from swing_edge.domain.portfolio.paper_trades import Side
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.migrations import upgrade
from swing_edge.infrastructure.persistence.repositories import (
    SqlLiveLedgerRepository,
    SqlSwingPlanRepository,
)


def _fill(symbol: str = "A", side: Side = Side.BUY) -> LiveFill:
    return LiveFill(
        datetime(2026, 12, 16, 4, 30, tzinfo=UTC), "live_v2", date(2026, 12, 15), symbol,
        side, 10, Decimal("101.05"), Decimal("4.20"), "card", Decimal("85.85"), 2,
        Decimal("131.30"),
    )  # fmt: skip


def test_ledger_round_trip_and_one_fill_per_lane_day_stock_side(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'l.db'}"
    upgrade(url)
    repo = SqlLiveLedgerRepository(make_session_factory(make_engine(url)))
    assert repo.add(_fill()) is True
    assert repo.add(_fill()) is False  # same lane/day/stock/side: stored once
    assert repo.add(_fill(side=Side.SELL)) is True
    (buy, sell) = repo.fills()
    assert buy == _fill() and buy.stop_price == Decimal("85.85") and sell.side is Side.SELL
    assert buy.hold_weeks == 2 and buy.target_price == Decimal("131.30")


def test_a_plan_saved_with_months_before_adr_0016_is_read_with_the_hold_capped(
    tmp_path: Path,
) -> None:
    url = f"sqlite:///{tmp_path / 'p.db'}"
    upgrade(url)
    sessions = make_session_factory(make_engine(url))
    line = (
        '{"symbol": "A", "entry": "next_open", "weight": 0.2, "stop_pct": 0.12, '
        '"hold_months": 2, "why": "x"}'
    )
    with sessions.begin() as session:
        session.execute(
            text(
                "INSERT INTO ai_swing_plans (as_of, regime, model, prompt_hash, lines) "
                f"VALUES ('2026-12-14', 'bullish', 'm', 'h', '[{line}]')"
            )
        )
    (plan,) = SqlSwingPlanRepository(sessions).all()
    assert plan.lines[0].hold_weeks == 3  # months are no longer a unit; capped at the maximum
