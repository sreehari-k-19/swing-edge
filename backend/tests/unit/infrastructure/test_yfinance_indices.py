from datetime import date
from typing import Any

import pandas as pd
import pytest

from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50
from swing_edge.infrastructure.market_data.yfinance_indices import YFinanceIndexSource

D1, D2 = date(2015, 4, 1), date(2015, 4, 2)


def frame(multi: bool) -> pd.DataFrame:
    data = {
        "Open": [8500.0, 8600.0],
        "High": [8550.0, float("nan")],
        "Low": [8450.0, 8550.0],
        "Close": [8520.0, 8590.0],
    }
    df = pd.DataFrame(data, index=pd.to_datetime([D1, D2]))
    if multi:
        df.columns = pd.MultiIndex.from_tuples([(c, "^NSEI") for c in df.columns])
    return df


@pytest.mark.parametrize("multi", [True, False])
def test_parses_and_skips_bad_rows(multi: bool) -> None:
    source = YFinanceIndexSource(download=lambda *a, **k: frame(multi))
    [bar] = source.bars_between(NIFTY_50, D1, D2)  # second row has NaN high
    assert (bar.index_name, bar.trade_date, bar.close) == (NIFTY_50, D1, 8520.0)


def test_unknown_index_and_empty_and_errors() -> None:
    def boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("429")

    with pytest.raises(DataSourceError, match="no backup ticker"):
        YFinanceIndexSource().bars_between("NIFTY BANK", D1, D2)
    assert YFinanceIndexSource(download=lambda *a, **k: None).bars_between(INDIA_VIX, D1, D2) == []
    with pytest.raises(DataSourceError, match="429"):
        YFinanceIndexSource(download=boom).bars_between(INDIA_VIX, D1, D2)
