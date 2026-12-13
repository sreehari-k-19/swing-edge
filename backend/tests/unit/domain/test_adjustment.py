from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.adjustment import (
    ActionKind,
    CorporateAction,
    FactorSegment,
    GapClass,
    GapSuspect,
    adjustment_factors,
    adjustment_segments,
    auto_action,
    classify_gap,
    find_split_gaps,
    gap_flows,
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


def flow_candles(ex: date, before: tuple[int, float], after: tuple[int, float]) -> list[Candle]:
    """20 bars each side: (volume, turnover) before and after the gap day."""
    out = []
    for i in range(20, 0, -1):
        out.append(Candle("ABC", ex - timedelta(days=i), 10, 10, 10, 10, before[0], before[1]))
    for i in range(1, 21):
        out.append(Candle("ABC", ex + timedelta(days=i), 5, 5, 5, 5, after[0], after[1]))
    return out


def test_gap_classification() -> None:
    ex = date(2024, 10, 28)
    gap = GapSuspect("ABC", ex, 100.0, 50.0, 2.0, 2.0)
    split = gap_flows(flow_candles(ex, (1000, 1e6), (2100, 1.05e6)), ex)
    crash = gap_flows(flow_candles(ex, (1000, 1e6), (900, 0.45e6)), ex)
    odd = gap_flows(flow_candles(ex, (1000, 1e6), (5000, 2.5e6)), ex)
    assert split == pytest.approx((2.1, 1.05))
    assert classify_gap(gap, split) is GapClass.SPLIT_LIKE
    assert classify_gap(gap, crash) is GapClass.CRASH_LIKE
    assert classify_gap(gap, odd) is GapClass.UNCLEAR
    assert classify_gap(gap, None) is GapClass.UNCLEAR
    assert gap_flows(flow_candles(ex, (1, 1.0), (1, 1.0))[:5], ex) is None


def test_auto_action_uses_implied_ratio() -> None:
    gap = GapSuspect("ABC", date(2024, 10, 28), 100.0, 40.0, 2.5, 2.5)
    action = auto_action(gap)
    assert (action.ratio, action.source) == (2.5, "auto_gap")
