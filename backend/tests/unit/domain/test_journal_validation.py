import pytest

from swing_edge.domain.journal.stats import r_stats
from swing_edge.domain.journal.validation import gate_b, monte_carlo, required_expectancy


def test_monte_carlo_bounds_and_determinism() -> None:
    trades = [2.0] * 45 + [-1.0] * 55
    a, b = monte_carlo(trades), monte_carlo(trades)
    assert a == b  # seeded
    assert 0.05 < a.drawdown_p95 < 0.30
    assert a.losing_streak_p95 >= 5
    assert monte_carlo([]).drawdown_p95 == 0.0


def test_all_losses_drawdown() -> None:
    mc = monte_carlo([-1.0] * 10, runs=10)
    assert mc.drawdown_p95 == pytest.approx(1 - 0.99**10)
    assert mc.losing_streak_p95 == 10


def test_gate_b_pass_and_fail() -> None:
    good = r_stats([2.0] * 120 + [-1.0] * 130)  # expectancy 0.44R, PF 1.85, 250 trades
    regimes = {"bullish": r_stats([1.0]), "neutral": r_stats([0.5]), "bearish": r_stats([-1.0])}
    checks = {
        c.name: c.passed for c in gate_b(good, regimes, monte_carlo([2.0] * 120 + [-1.0] * 130))
    }
    assert checks == {
        "expectancy_r": True,
        "profit_factor": True,
        "trades": True,
        "mc_drawdown_p95": True,
        "profitable_regimes": True,
    }
    weak = r_stats([1.0] * 50 + [-1.0] * 50)
    failed = {
        c.name
        for c in gate_b(weak, {"bullish": weak}, monte_carlo([1.0] * 50 + [-1.0] * 50))
        if not c.passed
    }
    assert failed == {"expectancy_r", "profit_factor", "trades", "profitable_regimes"}


def test_overfitting_guard_raises_bar() -> None:
    assert required_expectancy(20) == 0.3
    assert required_expectancy(21) == 0.4
    stats = r_stats([2.0] * 115 + [-1.0] * 135)  # 0.38R
    ok = {c.name: c.passed for c in gate_b(stats, {}, monte_carlo([0.0]), variants_tried=5)}
    strict = {c.name: c.passed for c in gate_b(stats, {}, monte_carlo([0.0]), variants_tried=25)}
    assert ok["expectancy_r"] and not strict["expectancy_r"]
