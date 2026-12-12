from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from swing_edge.core.clock import FixedClock
from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.market_data.nse_bhavcopy import (
    CachedBhavcopySymbols,
    NseBhavcopySource,
    bhavcopy_url,
    parse_bhavcopy,
    parse_bhavcopy_isins,
)
from swing_edge.infrastructure.market_data.raw_cache import RawCache
from tests.conftest import FIXTURES, zip_text

DAY = date(2024, 7, 5)


class FakeFetcher:
    def __init__(self, responses: dict[str, bytes | None]) -> None:
        self.responses = responses
        self.calls: list[str] = []

    def get(self, url: str) -> bytes | None:
        self.calls.append(url)
        return self.responses.get(url)


def test_urls_switch_format_on_udiff_start() -> None:
    assert bhavcopy_url(date(2024, 7, 5)).endswith(
        "/content/historical/EQUITIES/2024/JUL/cm05JUL2024bhav.csv.zip"
    )
    assert bhavcopy_url(date(2024, 7, 8)).endswith(
        "/content/cm/BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv.zip"
    )


@pytest.mark.parametrize("fixture", ["old_bhavcopy_zip", "udiff_bhavcopy_zip"])
def test_both_formats_parse_to_same_candles(fixture: str, request: pytest.FixtureRequest) -> None:
    candles = {c.symbol: c for c in parse_bhavcopy(request.getfixturevalue(fixture), DAY)}
    assert set(candles) == {"INFY", "RELIANCE"}  # EQ only; N3, BE and bad rows dropped
    rel = candles["RELIANCE"]
    assert (rel.open, rel.high, rel.low, rel.close) == (3107.65, 3197.0, 3096.0, 3177.25)
    assert rel.volume == 6134855
    assert rel.turnover == pytest.approx(19323716027.9)


def test_wrong_date_in_file_rejected(old_bhavcopy_zip: bytes) -> None:
    with pytest.raises(DataSourceError, match="contains rows dated"):
        parse_bhavcopy(old_bhavcopy_zip, date(2024, 7, 4))


@pytest.mark.parametrize(
    "payload",
    [b"not a zip", zip_text("x.txt", "hello"), zip_text("x.csv", "A,B\n1,2\n")],
)
def test_bad_files_rejected(payload: bytes) -> None:
    with pytest.raises(DataSourceError):
        parse_bhavcopy(payload, DAY)


def _source(tmp_path: Path, fetcher: FakeFetcher, today: date) -> NseBhavcopySource:
    clock = FixedClock(datetime(today.year, today.month, today.day, 12, tzinfo=UTC))
    return NseBhavcopySource(fetcher, RawCache(tmp_path), clock)


def test_download_is_cached(tmp_path: Path, old_bhavcopy_zip: bytes) -> None:
    fetcher = FakeFetcher({bhavcopy_url(DAY): old_bhavcopy_zip})
    source = _source(tmp_path, fetcher, date(2026, 12, 12))
    first = source.candles_for(DAY)
    second = source.candles_for(DAY)
    assert first == second
    assert len(fetcher.calls) == 1


def test_old_missing_day_is_remembered(tmp_path: Path) -> None:
    fetcher = FakeFetcher({})
    source = _source(tmp_path, fetcher, date(2026, 12, 12))
    assert source.candles_for(date(2024, 12, 25)) is None
    assert source.candles_for(date(2024, 12, 25)) is None
    assert len(fetcher.calls) == 1


def test_recent_missing_day_is_retried(tmp_path: Path) -> None:
    fetcher = FakeFetcher({})
    source = _source(tmp_path, fetcher, date(2026, 12, 12))
    source.candles_for(date(2026, 12, 11))  # maybe not published yet
    source.candles_for(date(2026, 12, 11))
    assert len(fetcher.calls) == 2


def test_two_digit_year_dates_accepted(old_bhavcopy_zip: bytes) -> None:
    text = (FIXTURES / "bhavcopy_old_20240705.csv").read_text().replace("05-JUL-2024", "05-Jul-24")
    candles = parse_bhavcopy(zip_text("cm05JUL2024bhav.csv", text), DAY)
    assert {c.symbol for c in candles} == {"INFY", "RELIANCE"}


def test_unparseable_file_fails_only_that_day(tmp_path: Path) -> None:
    text = (FIXTURES / "bhavcopy_old_20240705.csv").read_text().replace("05-JUL-2024", "2024/07/05")
    fetcher = FakeFetcher({bhavcopy_url(DAY): zip_text("cm05JUL2024bhav.csv", text)})
    source = _source(tmp_path, fetcher, date(2026, 12, 12))
    with pytest.raises(DataSourceError, match="unrecognised date"):
        source.candles_for(DAY)


def test_garbage_numbers_become_source_error(tmp_path: Path) -> None:
    header = (FIXTURES / "bhavcopy_old_20240705.csv").read_text().splitlines()[0]
    text = header + "\nABC,EQ,1,2,1,1,1,1,notanumber,1,05-JUL-2024,1,X,\nDEF,EQ,1,2,1,1,1,1,5\n"
    fetcher = FakeFetcher({bhavcopy_url(DAY): zip_text("cm05JUL2024bhav.csv", text)})
    source = _source(tmp_path, fetcher, date(2026, 12, 12))
    with pytest.raises(DataSourceError, match="cannot parse"):
        source.candles_for(DAY)


def test_isins_and_cached_symbols(
    tmp_path: Path, old_bhavcopy_zip: bytes, udiff_bhavcopy_zip: bytes
) -> None:
    assert parse_bhavcopy_isins(old_bhavcopy_zip)["RELIANCE"] == "INE002A01018"
    assert parse_bhavcopy_isins(udiff_bhavcopy_zip)["INFY"] == "INE009A01021"
    cache = RawCache(tmp_path)
    cache.write("bhavcopy", DAY, ".csv.zip", old_bhavcopy_zip)
    cache.write("bhavcopy", date(2024, 7, 8), ".csv.zip", b"not a zip")  # skipped
    symbols = {s.ticker: s.isin for s in CachedBhavcopySymbols(tmp_path).symbols()}
    assert symbols == {"BADCO": "INE000000000", "INFY": "INE009A01021", "RELIANCE": "INE002A01018"}
