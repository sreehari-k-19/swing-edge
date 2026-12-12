from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import inspect

from swing_edge.application.ports.repositories import PriceRepository
from swing_edge.domain.market.models import Candle
from swing_edge.infrastructure.persistence import migrations
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import SqlPriceRepository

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
