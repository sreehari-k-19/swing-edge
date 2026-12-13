import pytest

from swing_edge.domain.lab.gate import MIN_DSR, deflated_sharpe, expected_max_sharpe, lab_gate
from swing_edge.domain.portfolio.stats import PortfolioStats


def test_worked_example() -> None:
    # Monthly Sharpe 0.2 over 96 months, normal returns (skew 0, kurtosis 3).
    assert expected_max_sharpe(1, 96) == 0.0
    assert expected_max_sharpe(10, 96) == pytest.approx(0.160707, abs=1e-6)
    assert deflated_sharpe(0.2, 1, 96, 0.0, 3.0) == pytest.approx(0.973206, abs=1e-6)
    assert deflated_sharpe(0.2, 10, 96, 0.0, 3.0) == pytest.approx(0.647734, abs=1e-6)
    assert deflated_sharpe(0.2, 50, 96, -0.5, 5.0) == pytest.approx(0.383967, abs=1e-6)


def test_more_trials_never_raise_the_score() -> None:
    scores = [deflated_sharpe(0.25, n, 96, 0.0, 3.0) for n in (1, 2, 5, 20, 50)]
    assert scores == sorted(scores, reverse=True)


def test_bad_inputs() -> None:
    with pytest.raises(ValueError):
        deflated_sharpe(0.2, 0, 96, 0.0, 3.0)
    with pytest.raises(ValueError):
        deflated_sharpe(0.2, 5, 1, 0.0, 3.0)


def stats(cagr: float, sharpe: float, years: int = 8, profitable: int = 7) -> PortfolioStats:
    return PortfolioStats(cagr, 0.2, sharpe, 0.3, profitable, years)


def test_gate_table() -> None:
    spec, v2, nifty = stats(0.20, 1.0), stats(0.165, 0.89), stats(0.126, 0.79)
    checks = lab_gate(spec, v2, nifty, (0.30, 0.40), dsr=0.97, stable=True)
    names = [c.name for c in checks]
    assert names[:4] == ["excess_cagr", "sharpe", "mc_drawdown_p95", "profitable_years"]
    assert names[4:] == ["beats_momentum_v2", "deflated_sharpe", "stable_at_20pct"]
    assert all(c.passed for c in checks)
    weak = lab_gate(stats(0.16, 0.85), v2, nifty, (0.30, 0.40), dsr=MIN_DSR - 0.01, stable=False)
    by_name = {c.name: c.passed for c in weak}
    assert not by_name["beats_momentum_v2"] and not by_name["deflated_sharpe"]
    assert not by_name["stable_at_20pct"]
