"""Total return, excess Sharpe, sector cap and risk-adjusted momentum (v2.1 study)."""

import math
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from swing_edge.domain.market.dividends import dividend_rupees
from swing_edge.domain.portfolio.momentum import (
    MomentumParams,
    momentum_scores,
    risk_adjusted_scores,
    select_portfolio,
)
from swing_edge.domain.portfolio.total_return import (
    excess_sharpe,
    total_return_index,
    without_years,
)


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("Dividend - Rs 5/- Per Share", "5"),
        ("Interim Dividend - Re 0.60 Per Share", "0.60"),
        ("Interim Dividend - Rs 3 Per Share/Special Dividend - Rs 2.5 Per Share", "5.5"),
        ("Dividend - Rs 2/- Per Share / Face Value Split From Rs 10/- To Rs 2/-", "2"),
        ("Annual General Meeting/Dividend- Rs.1.25 Per Share", "1.25"),
        ("Face Value Split From Rs 10/- Per Share To Re 1/-", "0"),
    ],
)
def test_dividend_rupees(text: str, amount: str) -> None:
    assert dividend_rupees(text) == Decimal(amount)


def test_total_return_adds_the_daily_yield() -> None:
    idx = pd.date_range("2024-01-01", periods=3)
    tr = total_return_index(
        pd.Series([100.0, 101.0, 101.0], index=idx), pd.Series([2.52] * 3, index=idx)
    )
    assert tr.iloc[1] == pytest.approx(1.0101)
    assert tr.iloc[2] == pytest.approx(1.0101 * 1.0001)


def test_excess_sharpe_is_zero_at_the_risk_free_rate() -> None:
    idx = pd.date_range("2024-01-01", periods=61, freq="B")
    daily = 1.065 ** (1 / 252) - 1
    wobble = [daily + (0.001 if i % 2 else -0.001) for i in range(61)]
    equity = pd.Series(np.cumprod([1 + r for r in wobble]), index=idx)
    assert excess_sharpe(equity, 0.065) == pytest.approx(0.0, abs=0.1)
    assert excess_sharpe(equity, 0.0) > 1


def test_without_years_chains_the_rest() -> None:
    idx = pd.to_datetime(["2020-12-31", "2021-06-30", "2021-12-31", "2022-06-30"])
    equity = pd.Series([100.0, 200.0, 200.0, 220.0], index=idx)
    out = without_years(equity, {2021})
    assert math.isclose(out.iloc[-1] / out.iloc[0], 1.1)
    assert len(out) == 2


def test_sector_cap_skips_the_fourth_of_a_sector() -> None:
    scores = pd.Series({"A": 5.0, "B": 4.0, "C": 3.0, "D": 2.0, "E": 1.0})
    sectors = dict.fromkeys("ABCD", "IT")
    params = MomentumParams(top_n=4, buffer_rank=5)
    got = select_portfolio(scores, set("ABCDE"), {"D"}, params, sectors=sectors, max_per_sector=3)
    assert got == ["D", "A", "B", "E"]  # held D counts toward the cap, so C is skipped


def test_risk_adjusted_prefers_the_smoother_stock_without_look_ahead() -> None:
    idx = pd.date_range("2023-01-01", periods=200, freq="B")
    smooth = 100 * np.cumprod([1.002 if i % 2 else 1.001 for i in range(200)])
    rough = 100 * np.cumprod([1.06 if i % 2 else 0.946 for i in range(200)])
    closes = pd.DataFrame({"S": smooth, "R": rough}, index=idx)
    params = MomentumParams()
    out = risk_adjusted_scores(closes, params)
    assert out["S"].iloc[-1] > out["R"].iloc[-1]
    pd.testing.assert_frame_equal(out.iloc[:180], risk_adjusted_scores(closes.iloc[:180], params))
    assert out.shape == momentum_scores(closes, params).shape
