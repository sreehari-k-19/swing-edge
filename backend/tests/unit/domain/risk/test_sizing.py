from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.risk.settings import RiskSettings
from swing_edge.domain.risk.sizing import (
    compute_stop,
    compute_target,
    entry_zone,
    position_size,
    time_stop_due,
    to_tick,
)

S = RiskSettings()


@pytest.mark.parametrize(
    ("price", "up", "expected"),
    [("502.33", True, "502.35"), ("502.33", False, "502.30"), ("502.35", True, "502.35")],
)
def test_to_tick(price: str, up: bool, expected: str) -> None:
    assert to_tick(D(price), up=up) == D(expected)


def test_entry_zone() -> None:
    assert entry_zone(D("502.33"), D(16), S) == (D("502.30"), D("506.35"), D("510.35"))


@pytest.mark.parametrize(("close", "atr"), [(D(0), D(1)), (D(100), D(0))])
def test_entry_zone_invalid(close: D, atr: D) -> None:
    with pytest.raises(InvalidModelError):
        entry_zone(close, atr, S)


def test_stop_takes_tighter_of_swing_and_atr() -> None:
    # ATR stop 506 - 24 = 482; swing stop 489.95 is tighter (higher)
    assert compute_stop(D(506), D(490), D(16), S) == D("489.95")
    # swing far below: ATR stop wins
    assert compute_stop(D(506), D(450), D(16), S) == D(482)


def test_stop_clamped_to_8_percent() -> None:
    # ATR 50 -> ATR stop 431; swing 400 -> both wider than 8% (465.52) -> clamp
    assert compute_stop(D(506), D(400), D(50), S) == D("465.50")


@pytest.mark.parametrize(
    ("entry", "swing", "atr"),
    [(D(100), D(101), D(1)), (D(0), D(1), D(1)), (D(100), D(90), D(0))],
)
def test_no_valid_stop(entry: D, swing: D, atr: D) -> None:
    with pytest.raises(InvalidModelError):
        compute_stop(entry, swing, atr, S)


def test_target_is_at_least_2r() -> None:
    assert compute_target(D(506), D(482), S) == D(554)
    assert compute_target(D("506.35"), D("489.95"), S) == D("539.15")
    with pytest.raises(InvalidModelError):
        compute_target(D(100), D(100), S)


def test_position_size_by_risk() -> None:
    # Rs 1,000 risk, 24 per share -> 41 shares (20% cap of Rs 10 lakh is far away)
    assert position_size(D(506), D(482), D(1000), D(1_000_000), S) == 41


def test_position_size_capped_at_20_percent() -> None:
    # Tight stop would allow 1000 shares; 20% of 1 lakh / 506 = 39
    assert position_size(D(506), D(505), D(1000), D(100_000), S) == 39


def test_position_size_zero_cases() -> None:
    assert position_size(D(506), D(482), D(0), D(100_000), S) == 0
    assert position_size(D(506), D(482), D(10), D(100_000), S) == 0  # tiny budget
    assert position_size(D(506), D(482), D(100), D(0), S) == 0
    with pytest.raises(InvalidModelError):
        position_size(D(100), D(100), D(1000), D(100_000), S)


def test_time_stop() -> None:
    assert time_stop_due(7, D("0.9"), S)
    assert not time_stop_due(7, D(1), S)
    assert not time_stop_due(6, D(0), S)


@given(
    entry=st.decimals(min_value=10, max_value=20_000, places=2),
    atr_pct=st.decimals(min_value="0.005", max_value="0.2", places=3),
    swing_pct=st.decimals(min_value="0", max_value="0.3", places=3),
    capital=st.decimals(min_value=10_000, max_value=10_000_000, places=0),
)
def test_risk_invariants(entry: D, atr_pct: D, swing_pct: D, capital: D) -> None:
    atr = entry * atr_pct
    stop = compute_stop(entry, entry * (1 - swing_pct), atr, S)
    target = compute_target(entry, stop, S)
    budget = capital * S.risk_pct
    qty = position_size(entry, stop, budget, capital, S)
    assert stop < entry
    assert (entry - stop) / entry <= S.max_stop_pct + D("0.05") / entry  # one tick of rounding
    assert target - entry >= S.reward_r * (entry - stop)
    assert qty * (entry - stop) <= budget  # never risk more than the budget
    assert qty * entry <= capital * S.max_position_pct  # never more than 20% in one stock


def test_atr_only_stop_ignores_swing_low() -> None:
    wide = RiskSettings(use_swing_low=False, atr_stop_mult=D("2.5"))
    assert compute_stop(D(506), D(490), D(16), wide) == D(466)  # 506 - 40; swing 489.95 ignored
