from datetime import date

import pandas as pd
import pytest

from swing_edge.domain.ai.ranker import (
    DEFAULT_RANKER,
    gate_ai1,
    ranker_variants,
    rerank_order,
    training_rows,
    training_target,
)
from swing_edge.domain.portfolio.stats import PortfolioStats


def stats(cagr: float, sharpe: float) -> PortfolioStats:
    return PortfolioStats(cagr, 0.2, sharpe, 0.3, 6, 8)


def test_variants_move_one_setting_each() -> None:
    v = ranker_variants()
    assert len(v) == 7 and v["base"] == DEFAULT_RANKER
    assert v["depth -20%"].max_depth == 2 and v["depth +20%"].max_depth == 5
    assert v["trees +20%"].n_estimators == 240
    assert v["learning rate -20%"].learning_rate == pytest.approx(0.04)


def test_purged_training_window() -> None:
    ends = pd.date_range("2018-01-31", "2020-12-31", freq="ME").date
    data = pd.DataFrame({"as_of": list(ends), "label": 0.0})
    rows = training_rows(data, date(2020, 1, 1))
    assert rows["as_of"].min() >= date(2017, 1, 1)
    assert rows["as_of"].max() == date(2019, 10, 31)  # Nov and Dec 2019 purged


def test_target_is_monthly_percentile() -> None:
    d = date(2020, 1, 31)
    rows = pd.DataFrame({"as_of": [d, d, d], "label": [1.5, -0.8, 0.0]})
    assert list(training_target(rows)) == pytest.approx([1.0, 1 / 3, 2 / 3])


def test_rerank_order_keeps_ties_stable() -> None:
    assert rerank_order({"A": 0.1, "B": 0.3, "C": 0.1}) == ["B", "A", "C"]


def test_gate_pass_and_guard() -> None:
    ok = gate_ai1(
        stats(0.20, 1.0), stats(0.17, 0.9), (0.33, 0.32), (6, 8), stable=True, variants_tried=7
    )
    assert all(c.passed for c in ok)
    strict = gate_ai1(
        stats(0.20, 1.0), stats(0.175, 0.9), (0.33, 0.32), (6, 8), stable=True, variants_tried=21
    )
    assert not strict[0].passed  # +2.5% is below the raised +3% bar
    bad = gate_ai1(
        stats(0.18, 0.8), stats(0.17, 0.9), (0.40, 0.32), (4, 8), stable=False, variants_tried=7
    )
    assert [c.passed for c in bad] == [False, False, False, False, False]
