from datetime import date
from typing import Any

import pandas as pd
import pytest

from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.market_data.yfinance_closes import YFinanceCloseSource

DAY = date(2024, 7, 5)


def multi(values: dict[str, float]) -> pd.DataFrame:
    cols = pd.MultiIndex.from_tuples([("Close", f"{s}.NS") for s in values])
    return pd.DataFrame([list(values.values())], columns=cols, index=[pd.Timestamp(DAY)])


def test_reads_multiindex_and_skips_nan() -> None:
    frame = multi({"AAA": 101.5, "BBB": float("nan")})
    source = YFinanceCloseSource(download=lambda *a, **k: frame)
    assert source.closes_for(["AAA", "BBB", "CCC"], DAY) == {"AAA": 101.5}


def test_single_ticker_series_frame() -> None:
    frame = pd.DataFrame({"Close": [99.0]}, index=[pd.Timestamp(DAY)])
    assert YFinanceCloseSource(download=lambda *a, **k: frame).closes_for(["AAA"], DAY) == {
        "AAA": 99.0
    }


@pytest.mark.parametrize("result", [None, pd.DataFrame()])
def test_empty_results(result: Any) -> None:
    assert YFinanceCloseSource(download=lambda *a, **k: result).closes_for(["AAA"], DAY) == {}


def test_no_symbols_no_call_and_errors_wrapped() -> None:
    def boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("429")

    source = YFinanceCloseSource(download=boom)
    assert source.closes_for([], DAY) == {}
    with pytest.raises(DataSourceError, match="429"):
        source.closes_for(["AAA"], DAY)
