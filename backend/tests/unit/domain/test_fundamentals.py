from datetime import date

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot, latest_known


def snap(symbol: str, day: date, roe: float) -> FundamentalsSnapshot:
    return FundamentalsSnapshot(symbol, day, "yfinance", roe_pct=roe)


def test_latest_known_never_looks_ahead() -> None:
    snaps = [
        snap("ABC", date(2026, 1, 5), 10.0),
        snap("ABC", date(2026, 1, 12), 11.0),
        snap("XYZ", date(2026, 1, 1), 5.0),
    ]
    assert latest_known(snaps, "ABC", date(2026, 1, 11)).roe_pct == 10.0  # type: ignore[union-attr]
    assert latest_known(snaps, "ABC", date(2026, 1, 12)).roe_pct == 11.0  # type: ignore[union-attr]
    assert latest_known(snaps, "ABC", date(2026, 1, 4)) is None


def test_bad_symbol() -> None:
    with pytest.raises(InvalidModelError):
        snap("abc", date(2026, 1, 1), 1.0)
