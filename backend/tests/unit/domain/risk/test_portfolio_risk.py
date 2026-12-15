import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from swing_edge.domain.risk.portfolio_risk import (
    beta,
    correlation_pairs,
    cvar,
    value_at_risk,
    volatility,
)


def _r(values: list[float]) -> pd.Series:
    return pd.Series(values, index=pd.date_range("2026-01-01", periods=len(values)))


def test_beta_of_double_market_is_two() -> None:
    market = _r([0.01, -0.02, 0.015, 0.0, -0.01, 0.02])
    assert beta(market * 2, market) == pytest.approx(2.0)


def test_beta_needs_data_and_market_movement() -> None:
    assert beta(_r([0.01]), _r([0.01])) is None
    assert beta(_r([0.01, 0.02, 0.03]), _r([0.0, 0.0, 0.0])) is None


def test_var_and_cvar_on_known_tail() -> None:
    returns = _r([-0.10, -0.05] + [0.01] * 18)
    # 5% quantile sits 95% of the way from -0.10 to -0.05
    assert value_at_risk(returns, 0.95) == pytest.approx(0.0525)
    assert cvar(returns, 0.95) == pytest.approx(0.10)  # only the worst day is in the tail


def test_var_none_when_too_short() -> None:
    assert value_at_risk(_r([0.01] * 5), 0.95) is None
    assert cvar(_r([0.01] * 5), 0.95) is None


def test_volatility_is_annualised() -> None:
    r = _r([0.01, -0.01] * 10)
    assert volatility(r) == pytest.approx(float(r.std()) * np.sqrt(252))


def test_correlation_pairs_flag_only_high() -> None:
    a = _r([0.01, -0.02, 0.03, -0.01, 0.02, 0.0])
    frame = pd.DataFrame({"A": a, "B": a * 1.5, "C": _r([0.02, 0.01, -0.03, 0.0, 0.0, 0.01])})
    pairs = correlation_pairs(frame, threshold=0.8)
    assert [(p.first, p.second) for p in pairs] == [("A", "B")]
    assert pairs[0].correlation == pytest.approx(1.0)


@given(st.lists(st.floats(-0.2, 0.2), min_size=30, max_size=80))
def test_cvar_is_at_least_var(values: list[float]) -> None:
    returns = _r(values)
    var, tail = value_at_risk(returns, 0.95), cvar(returns, 0.95)
    assert var is not None and tail is not None
    assert tail >= var - 1e-9


def test_volatility_needs_two_returns() -> None:
    assert volatility(_r([0.01])) is None
