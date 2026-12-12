from dataclasses import FrozenInstanceError
from datetime import date

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import (
    Candle,
    DeliveryRecord,
    IndexBar,
    Regime,
    Symbol,
    is_equity_isin,
)

D = date(2026, 12, 11)


def candle(**overrides: object) -> Candle:
    fields: dict[str, object] = {
        "symbol": "ABC",
        "trade_date": D,
        "open": 100.0,
        "high": 105.0,
        "low": 98.0,
        "close": 103.0,
        "volume": 10_000,
    }
    fields.update(overrides)
    return Candle(**fields)  # type: ignore[arg-type]


def test_valid_candle() -> None:
    c = candle(turnover=1_030_000.0)
    assert c.close == 103.0


def test_candle_is_immutable() -> None:
    with pytest.raises(FrozenInstanceError):
        candle().close = 1.0  # type: ignore[misc]


@pytest.mark.parametrize(
    "overrides",
    [
        {"open": 0.0},
        {"close": -1.0},
        {"high": float("nan")},
        {"high": 101.0},  # below close 103
        {"low": 101.0},  # above open 100
        {"volume": -1},
        {"turnover": -5.0},
        {"symbol": "abc"},
        {"symbol": ""},
    ],
)
def test_invalid_candle(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidModelError):
        candle(**overrides)


@pytest.mark.parametrize("ticker", ["RELIANCE", "M&M", "BAJAJ-AUTO"])
def test_valid_tickers(ticker: str) -> None:
    assert Symbol(ticker).ticker == ticker


@pytest.mark.parametrize("ticker", ["", " TCS", "infy"])
def test_invalid_tickers(ticker: str) -> None:
    with pytest.raises(InvalidModelError):
        Symbol(ticker)


def test_regime_values() -> None:
    assert Regime("bullish") is Regime.BULLISH


@pytest.mark.parametrize(
    "args",
    [
        ("nifty 50", D, 1.0, 2.0, 0.5, 1.5),
        ("NIFTY 50", D, 0.0, 2.0, 0.5, 1.5),
        ("NIFTY 50", D, 1.0, 1.2, 0.5, 1.5),  # high below close
        ("NIFTY 50", D, 1.0, 2.0, 1.1, 1.5),  # low above open
    ],
)
def test_invalid_index_bar(args: tuple[object, ...]) -> None:
    with pytest.raises(InvalidModelError):
        IndexBar(*args)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "args",
    [("ABC", D, 100, 101, 50.0), ("ABC", D, 100, -1, 50.0), ("ABC", D, 100, 50, 100.5)],
)
def test_invalid_delivery(args: tuple[object, ...]) -> None:
    with pytest.raises(InvalidModelError):
        DeliveryRecord(*args)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("isin", "ok"), [("INE002A01018", True), ("INF204KB17I5", False), (None, False)]
)
def test_is_equity_isin(isin: str | None, ok: bool) -> None:
    assert is_equity_isin(isin) is ok
