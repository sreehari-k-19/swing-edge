from datetime import date, timedelta

import pandas as pd
import pytest

from swing_edge.domain.ai.lanes import MIN_DAYS_FOR_VERDICT, curve_with_start, summarize_lane


def _curve(values: list[float], start: date = date(2026, 1, 1)) -> pd.Series:
    return pd.Series(values, index=[start + timedelta(days=i) for i in range(len(values))])


def test_empty_lane_says_nothing_yet() -> None:
    row = summarize_lane("AI plan", pd.Series(dtype=float), pd.Series(dtype=float), [])
    assert row.has_data is False
    assert row.total is None
    assert row.max_drawdown is None
    assert row.days == 0
    assert row.too_early is True


def test_total_drawdown_and_benchmark() -> None:
    equity = _curve([1.0, 1.2, 0.9, 1.1])
    bench = _curve([1.0, 1.0, 1.0, 1.05])
    row = summarize_lane("v2", equity, bench, [0.1, -0.05, 0.02])
    assert row.total == pytest.approx(0.10)
    assert row.benchmark_total == pytest.approx(0.05)
    assert row.max_drawdown == pytest.approx(0.25)  # 1.2 -> 0.9
    assert row.trades == 3
    assert row.win_rate == pytest.approx(2 / 3)
    assert row.days == 3  # first to last date


def test_no_trades_gives_no_win_rate() -> None:
    row = summarize_lane("v2", _curve([1.0, 1.01]), pd.Series(dtype=float), [])
    assert row.win_rate is None
    assert row.benchmark_total is None


def test_short_history_is_marked_too_early() -> None:
    short = summarize_lane("a", _curve([1.0] * 10), pd.Series(dtype=float), [])
    enough = _curve([1.0] * (MIN_DAYS_FOR_VERDICT + 1))
    long = summarize_lane("a", enough, pd.Series(dtype=float), [])
    assert short.too_early is True
    assert long.too_early is False


def test_span_is_calendar_days_not_row_count() -> None:
    sparse = pd.Series([1.0, 1.1], index=[date(2026, 1, 1), date(2026, 5, 1)])
    row = summarize_lane("a", sparse, pd.Series(dtype=float), [])
    assert row.days == 120
    assert row.too_early is False


def test_curve_with_start_counts_the_first_period() -> None:
    after_first = pd.Series([1.05], index=[date(2026, 2, 1)])
    curve = curve_with_start(date(2026, 1, 1), after_first)
    assert list(curve) == [1.0, 1.05]
    row = summarize_lane("picks", curve, pd.Series(dtype=float), [0.05])
    assert row.total == pytest.approx(0.05)
    assert curve_with_start(date(2026, 1, 1), pd.Series(dtype=float)).empty
