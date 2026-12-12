from datetime import date, timedelta

import pandas as pd
import pytest

from swing_edge.domain.market.universe import (
    MEMBER_COLUMNS,
    MIN_AVG_TURNOVER,
    TURNOVER_WINDOW_DAYS,
    eligible_universe,
)

D0 = date(2024, 1, 1)
DAYS = [D0 + timedelta(days=i) for i in range(30)]
T = MIN_AVG_TURNOVER


def frame(rows: list[tuple[str, date, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["symbol", "trade_date", "close", "turnover"])


def daily(
    symbol: str, close: float, turnover: float, skip: set[int] | None = None
) -> list[tuple[str, date, float, float]]:
    skip = skip or set()
    return [(symbol, d, close, turnover) for i, d in enumerate(DAYS) if i not in skip]


def members_on(result: pd.DataFrame, day: date) -> set[str]:
    return set(result.loc[result["trade_date"] == day, "symbol"])


def test_liquid_stock_joins_after_warm_up() -> None:
    result = eligible_universe(frame(daily("LIQ", 100.0, T)))
    first = DAYS[TURNOVER_WINDOW_DAYS - 1]
    assert result["trade_date"].min() == first
    assert members_on(result, first) == {"LIQ"}
    assert list(result.columns) == list(MEMBER_COLUMNS)
    assert result["avg_turnover"].iloc[0] == pytest.approx(T)


def test_price_floor_and_turnover_floor() -> None:
    rows = daily("CHEAP", 49.9, 10 * T) + daily("THIN", 500.0, 0.99 * T) + daily("OK", 50.0, T)
    assert members_on(eligible_universe(frame(rows)), DAYS[-1]) == {"OK"}


def test_missing_days_count_as_zero_turnover() -> None:
    # Trades 16 of the last 20 days at 1.2x threshold: average = 16 * 1.2 / 20 = 0.96x -> out
    rows = daily("GAPPY", 100.0, 1.2 * T, skip={26, 27, 28, 29}) + daily("FULL", 100.0, T)
    result = eligible_universe(frame(rows))
    assert members_on(result, DAYS[25]) == {"GAPPY", "FULL"}
    assert members_on(result, DAYS[29]) == {"FULL"}


def test_must_trade_today_and_enough_days() -> None:
    # Huge turnover but traded only 10 of the 20 days -> never in
    rows = daily("BURST", 100.0, 100 * T, skip=set(range(10, 20)) | set(range(20, 30, 2)))
    rows += daily("REF", 100.0, T)  # defines the market days
    result = eligible_universe(frame(rows))
    assert "BURST" not in set(result["symbol"])


def test_no_look_ahead() -> None:
    # Turnover jumps on day 25; day 24 membership must not change.
    rows = [("JUMP", d, 100.0, (100 * T if i >= 25 else 0.1 * T)) for i, d in enumerate(DAYS)]
    before = eligible_universe(frame(rows[:25]))
    after = eligible_universe(frame(rows))
    assert members_on(before, DAYS[24]) == members_on(after, DAYS[24]) == set()
    assert "JUMP" in members_on(after, DAYS[29])


def test_empty_frame() -> None:
    assert eligible_universe(frame([])).empty
