from datetime import date, timedelta

import pandas as pd
import pytest

from swing_edge.domain.portfolio.momentum import (
    MomentumParams,
    is_weak_market,
    momentum_scores,
    month_ends,
    select_portfolio,
)
from swing_edge.domain.portfolio.stats import (
    PortfolioStats,
    gate_b_v2,
    mc_drawdown,
    monthly_returns,
    portfolio_stats,
    yearly_returns,
)

P = MomentumParams(lookback=4, skip=1, top_n=2, buffer_rank=3)


def test_scores_skip_latest_month() -> None:
    closes = pd.DataFrame({"A": [100.0, 110.0, 120.0, 130.0, 200.0]})
    s = momentum_scores(closes, P)
    assert s["A"].iloc[4] == pytest.approx(130.0 / 100.0 - 1)  # ignores the jump to 200
    assert s["A"].iloc[:4].isna().all()


def test_select_with_buffer_and_weak_market() -> None:
    scores = pd.Series({"A": 0.5, "B": 0.4, "C": 0.3, "D": 0.2, "E": None})
    eligible = {"A", "B", "C", "D", "E"}
    assert select_portfolio(scores, eligible, set(), P) == ["A", "B"]
    # C is held at rank 3 (inside the buffer): kept, plus the best new one
    assert select_portfolio(scores, eligible, {"C"}, P) == ["C", "A"]
    # D held at rank 4 (outside the buffer): dropped
    assert select_portfolio(scores, eligible, {"D"}, P) == ["A", "B"]
    assert select_portfolio(scores, eligible, {"C", "D"}, P, allow_new=False) == ["C"]
    assert select_portfolio(scores, {"B"}, set(), P) == ["B"]  # only the eligible


def test_month_ends_and_weak_market() -> None:
    days = [date(2024, 1, 30), date(2024, 1, 31), date(2024, 2, 1), date(2024, 2, 29)]
    assert month_ends(days) == [date(2024, 1, 31), date(2024, 2, 29)]
    assert is_weak_market("bearish") and is_weak_market(None)
    assert not is_weak_market("neutral")


def curve(values: list[float], start: date = date(2023, 1, 2)) -> pd.Series:
    return pd.Series(values, index=[start + timedelta(days=i * 35) for i in range(len(values))])


def test_portfolio_stats_and_helpers() -> None:
    eq = curve(
        [100.0, 110.0, 99.0, 121.0, 130.0, 125.0, 140.0, 150.0, 160.0, 150.0, 170.0, 180.0, 200.0]
    )
    s = portfolio_stats(eq)
    assert s.cagr > 0.5 and s.max_drawdown == pytest.approx(0.1)
    assert s.years == 2 and s.profitable_years == 2
    assert len(monthly_returns(eq)) == 12
    assert set(yearly_returns(eq)) == {2023, 2024}
    assert portfolio_stats(curve([100.0])).years == 0
    assert 0.0 < mc_drawdown(monthly_returns(eq)) < 0.5
    assert mc_drawdown([]) == 0.0


def test_gate_b_v2() -> None:
    strat = PortfolioStats(0.20, 0.18, 1.1, 0.22, 7, 9)
    bench = PortfolioStats(0.12, 0.16, 0.75, 0.35, 6, 9)
    assert all(c.passed for c in gate_b_v2(strat, bench, 0.33, 0.40))
    weak = PortfolioStats(0.13, 0.18, 0.7, 0.22, 5, 9)
    failed = {c.name for c in gate_b_v2(weak, bench, 0.45, 0.40) if not c.passed}
    assert failed == {"excess_cagr", "sharpe", "mc_drawdown_p95", "profitable_years"}
