import math

import pandas as pd
import pytest

from swing_edge.domain.journal.stats import max_drawdown, r_stats


def test_r_stats() -> None:
    s = r_stats([2.0, -1.0, 2.0, -1.0, -1.0], pd.Series([100.0, 120.0, 90.0, 130.0]))
    assert s.trades == 5
    assert s.win_rate == 0.4
    assert (s.avg_win_r, s.avg_loss_r) == (2.0, -1.0)
    assert s.expectancy_r == pytest.approx(0.2)
    assert s.profit_factor == pytest.approx(4 / 3)
    assert s.max_drawdown == pytest.approx(0.25)


def test_edge_cases() -> None:
    empty = r_stats([])
    assert (empty.trades, empty.win_rate, empty.expectancy_r) == (0, 0.0, 0.0)
    assert math.isinf(r_stats([1.0]).profit_factor)
    assert max_drawdown(pd.Series(dtype=float)) == 0.0
