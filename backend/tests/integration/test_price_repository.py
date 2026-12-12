from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import inspect

from swing_edge.application.ports.repositories import PriceRepository
from swing_edge.domain.market.adjustment import FactorSegment
from swing_edge.domain.market.models import Candle, DeliveryRecord, IndexBar
from swing_edge.infrastructure.persistence import migrations
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlDeliveryRepository,
    SqlIndexRepository,
    SqlPriceRepository,
)

pytestmark = pytest.mark.integration

D0 = date(2026, 12, 1)
EXPECTED_TABLES = {
    "symbols",
    "prices_daily",
    "corp_actions",
    "index_daily",
    "fii_dii",
    "delivery",
    "events",
    "fundamentals",
    "news",
    "signals",
    "trade_cards",
    "trades",
    "job_runs",
}


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    url = f"sqlite:///{tmp_path / 'nested' / 'test.db'}"
    migrations.upgrade(url)
    return url


@pytest.fixture
def repo(db_url: str) -> PriceRepository:
    return SqlPriceRepository(make_session_factory(make_engine(db_url)))


def candle(symbol: str, day: date, close: float = 100.0) -> Candle:
    return Candle(symbol, day, 100.0, max(close, 100.0) + 1, min(close, 100.0) - 1, close, 1000)


def test_migration_creates_all_tables(db_url: str) -> None:
    tables = set(inspect(make_engine(db_url)).get_table_names())
    assert tables >= EXPECTED_TABLES


def test_write_and_read_candle(repo: PriceRepository) -> None:
    assert repo.upsert_candles([candle("ABC", D0)]) == 1
    assert repo.get_candles("ABC", D0, D0) == [candle("ABC", D0)]


def test_upsert_replaces_same_day(repo: PriceRepository) -> None:
    repo.upsert_candles([candle("ABC", D0, close=100.0)])
    repo.upsert_candles([candle("ABC", D0, close=110.0)])
    [stored] = repo.get_candles("ABC", D0, D0)
    assert stored.close == 110.0


def test_range_filter_and_order(repo: PriceRepository) -> None:
    days = [D0 + timedelta(days=i) for i in range(5)]
    repo.upsert_candles([candle("ABC", d) for d in reversed(days)] + [candle("XYZ", D0)])
    got = repo.get_candles("ABC", days[1], days[3])
    assert [c.trade_date for c in got] == days[1:4]


def test_latest_trade_date(repo: PriceRepository) -> None:
    assert repo.latest_trade_date() is None
    repo.upsert_candles([candle("ABC", D0), candle("XYZ", D0 + timedelta(days=2))])
    assert repo.latest_trade_date() == D0 + timedelta(days=2)


def test_large_batch_crosses_chunk_size(repo: PriceRepository) -> None:
    rows = [candle(f"S{i}", D0) for i in range(2500)]
    assert repo.upsert_candles(rows) == 2500
    assert repo.upsert_candles([]) == 0


def test_trade_dates_in_range(repo: PriceRepository) -> None:
    days = [D0 + timedelta(days=i) for i in range(4)]
    repo.upsert_candles([candle("ABC", d) for d in days] + [candle("XYZ", days[1])])
    assert repo.trade_dates(days[1], days[2]) == {days[1], days[2]}


def test_adjustment_segments_applied_and_reset(repo: PriceRepository) -> None:
    days = [D0 + timedelta(days=i) for i in range(4)]
    repo.upsert_candles([candle("ABC", d, close=100.0) for d in days])
    ex = days[2]
    repo.apply_adjustment(
        "ABC", [FactorSegment(days[1], ex, 0.5), FactorSegment(None, days[1], 0.25)]
    )
    adjusted = repo.get_candles("ABC", days[0], days[3], adjusted=True)
    assert [c.close for c in adjusted] == [25.0, 50.0, 100.0, 100.0]
    assert [c.volume for c in adjusted] == [4000, 2000, 1000, 1000]
    assert repo.get_candles("ABC", days[0], days[0])[0].close == 100.0  # raw kept
    repo.apply_adjustment("ABC", [])
    assert [c.close for c in repo.get_candles("ABC", days[0], days[3], adjusted=True)] == [
        100.0
    ] * 4


def test_symbols_and_liquid_symbols(repo: PriceRepository) -> None:
    def c(symbol: str, day: date, turnover: float) -> Candle:
        return Candle(symbol, day, 10.0, 10.0, 10.0, 10.0, 1, turnover)

    repo.upsert_candles(
        [
            c("LIQ", D0, 30e7),
            c("LIQ", D0 + timedelta(1), 10e7),
            c("THIN", D0, 1e7),
            c("THIN", D0 + timedelta(1), 39e7),
            c("DRY", D0, 1e7),
        ]
    )
    assert repo.symbols() == ["DRY", "LIQ", "THIN"]
    assert repo.liquid_symbols(20e7, window_days=2) == ["LIQ", "THIN"]  # THIN: (1+39)/2 = 20
    assert repo.liquid_symbols(25e7, window_days=2) == ["LIQ"]


def test_index_and_delivery_repositories(db_url: str) -> None:
    sessions = make_session_factory(make_engine(db_url))
    indices, delivery = SqlIndexRepository(sessions), SqlDeliveryRepository(sessions)
    bar = IndexBar("NIFTY 50", D0, 100.0, 110.0, 90.0, 105.0)
    assert indices.upsert_bars([bar, IndexBar("INDIA VIX", D0, 15.0, 15.0, 13.0, 14.0)]) == 2
    assert indices.upsert_bars([IndexBar("NIFTY 50", D0, 100.0, 120.0, 90.0, 115.0)]) == 1
    [stored] = indices.get_bars("NIFTY 50", D0, D0)
    assert stored.close == 115.0
    assert indices.trade_dates(D0, D0) == {D0}

    rec = DeliveryRecord("ABC", D0, 1000, 600, 60.0)
    assert delivery.upsert_delivery([rec]) == 1
    assert delivery.get_delivery("ABC", D0, D0) == [rec]
    assert delivery.trade_dates(D0, D0 + timedelta(1)) == {D0}
