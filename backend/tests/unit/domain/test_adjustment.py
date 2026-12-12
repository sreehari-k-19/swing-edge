from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.adjustment import (
    ActionKind,
    CorporateAction,
    FactorSegment,
    adjustment_factors,
    adjustment_segments,
    find_split_gaps,
    match_ratio,
    reconcile,
)
from swing_edge.domain.market.models import Candle

D = date(2024, 10, 24)
EX_LAST = date(2024, 10, 29)


def bar(day: date, open_: float, close: float, symbol: str = "RELIANCE") -> Candle:
    return Candle(symbol, day, open_, max(open_, close) + 1, min(open_, close) - 1, close, 1000)


def action(ex: date, ratio: float, source: str = "yfinance") -> CorporateAction:
    return CorporateAction("RELIANCE", ex, ActionKind.SPLIT, ratio, source)


# RELIANCE 1:1 bonus, ex-date 2024-10-28 (real prices from NSE bhavcopy)
REL = [
    bar(date(2024, 10, 24), 2700.0, 2679.6),
    bar(date(2024, 10, 25), 2687.0, 2655.7),
    bar(date(2024, 10, 28), 1337.0, 1334.35),
    bar(date(2024, 10, 29), 1335.0, 1340.0),
]


def test_finds_real_bonus_gap() -> None:
    [gap] = find_split_gaps(REL)
    assert gap.ex_date == date(2024, 10, 28)
    assert gap.matched_ratio == 2.0
    assert gap.implied_ratio == pytest.approx(1.986, abs=0.001)


def test_ignores_normal_moves() -> None:
    bars = [bar(D, 100, 100), bar(D + timedelta(1), 85, 84)]  # 15% drop
    assert find_split_gaps(bars) == []


@pytest.mark.parametrize(
    ("implied", "expected"), [(1.98, 2.0), (4.9, 5.0), (1.34, 4 / 3), (1.7, None), (7.0, None)]
)
def test_match_ratio(implied: float, expected: float | None) -> None:
    assert match_ratio(implied) == expected


def test_segments_and_factors_two_actions() -> None:
    a1, a2 = action(date(2017, 9, 7), 2.0), action(date(2024, 10, 28), 2.0)
    assert adjustment_segments([a1, a2]) == [
        FactorSegment(date(2017, 9, 7), date(2024, 10, 28), 0.5),
        FactorSegment(None, date(2017, 9, 7), 0.25),
    ]
    days = [date(2017, 9, 6), date(2017, 9, 7), date(2024, 10, 25), date(2024, 10, 28)]
    assert adjustment_factors(days, [a2, a1]) == [0.25, 0.5, 0.5, 1.0]


def test_adjusted_series_has_no_gap() -> None:
    factors = adjustment_factors([b.trade_date for b in REL], [action(date(2024, 10, 28), 2.0)])
    adjusted_prev_close = REL[1].close * factors[1]
    assert REL[2].open / adjusted_prev_close == pytest.approx(1.007, abs=0.001)


def test_no_actions_means_factor_one() -> None:
    assert adjustment_factors([D], []) == [1.0]


def test_reconcile_prefers_manual_and_lists_unexplained() -> None:
    yf = action(date(2024, 10, 28), 2.0)
    manual = action(date(2024, 10, 28), 2.0, source="manual")
    gaps = find_split_gaps(REL) + find_split_gaps(
        [bar(date(2020, 3, 20), 500, 500), bar(date(2020, 3, 23), 380, 370)]
    )
    result = reconcile([yf, manual], gaps, as_of=date(2024, 12, 31))
    assert result.accepted == (manual,)
    assert [g.ex_date for g in result.unexplained] == [date(2020, 3, 23)]


def test_reconcile_matches_within_window() -> None:
    off_by_one = action(date(2024, 10, 27), 2.0)
    assert reconcile([off_by_one], find_split_gaps(REL), as_of=EX_LAST).unexplained == ()


@pytest.mark.parametrize("ratio", [0.0, -2.0, 1.0])
def test_bad_ratio(ratio: float) -> None:
    with pytest.raises(InvalidModelError):
        action(D, ratio)


@given(st.lists(st.sampled_from([1.25, 1.5, 2.0, 5.0, 10.0, 0.1]), min_size=1, max_size=4))
def test_oldest_factor_is_product_of_all(ratios: list[float]) -> None:
    acts = [action(D + timedelta(days=30 * i), r) for i, r in enumerate(ratios)]
    expected = 1.0
    for r in ratios:
        expected /= r
    assert adjustment_factors([D - timedelta(days=1)], acts)[0] == pytest.approx(expected)


def test_reconcile_ignores_future_ex_dates() -> None:
    announced = action(date(2024, 11, 5), 2.0, source="nse")
    result = reconcile([announced], [], as_of=EX_LAST)
    assert result.accepted == ()


def test_nse_beats_yfinance() -> None:
    nse = action(date(2024, 10, 28), 2.0, source="nse")
    yf = action(date(2024, 10, 28), 2.0)
    assert reconcile([yf, nse], [], as_of=EX_LAST).accepted == (nse,)
