from datetime import date, timedelta

from swing_edge.application.use_cases.build_universe import build_universe
from swing_edge.domain.market.models import Candle
from swing_edge.domain.market.universe import MIN_AVG_TURNOVER
from tests.fakes import MemoryPrices, MemorySymbols, MemoryUniverse

START = date(2023, 11, 1)


def bar(symbol: str, day: date, turnover: float) -> Candle:
    return Candle(symbol, day, 100.0, 100.0, 100.0, 100.0, 1000, turnover)


def test_builds_across_year_boundary_with_warm_up() -> None:
    days = [START + timedelta(days=i) for i in range(120)]  # Nov 2023 .. Feb 2024
    prices = MemoryPrices()
    prices.upsert_candles(bar("LIQ", d, MIN_AVG_TURNOVER) for d in days)
    prices.upsert_candles(bar("THIN", d, MIN_AVG_TURNOVER / 10) for d in days)
    universe = MemoryUniverse()

    report = build_universe(prices, universe, MemorySymbols(), date(2024, 1, 1), days[-1])

    # Warm-up history from 2023 makes 1 Jan 2024 eligible immediately.
    assert universe.members_on(date(2024, 1, 1)) == ["LIQ"]
    assert universe.members_on(days[-1]) == ["LIQ"]
    assert universe.members_on(date(2023, 12, 31)) == []  # outside requested range
    assert (report.min_members, report.max_members) == (1, 1)
    assert report.days == (days[-1] - date(2024, 1, 1)).days + 1


def test_empty_store() -> None:
    report = build_universe(
        MemoryPrices(), MemoryUniverse(), MemorySymbols(), date(2024, 1, 1), date(2024, 2, 1)
    )
    assert (report.days, report.rows, report.median_members) == (0, 0, 0.0)


def test_etfs_excluded() -> None:
    days = [START + timedelta(days=i) for i in range(120)]
    prices = MemoryPrices()
    for sym in ("LIQ", "GOLDBEES", "NOISIN"):
        prices.upsert_candles(bar(sym, d, MIN_AVG_TURNOVER) for d in days)
    universe = MemoryUniverse()
    isins = {"LIQ": "INE002A01018", "GOLDBEES": "INF204KB17I5"}
    build_universe(prices, universe, MemorySymbols(isins), date(2024, 1, 1), days[-1])
    assert universe.members_on(days[-1]) == ["LIQ", "NOISIN"]  # unknown ISIN kept
