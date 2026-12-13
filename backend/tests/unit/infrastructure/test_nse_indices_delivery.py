from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from swing_edge.core.clock import FixedClock
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, NIFTY_200
from swing_edge.infrastructure.market_data.nse_delivery import (
    NseDeliverySource,
    delivery_url,
    parse_mto,
)
from swing_edge.infrastructure.market_data.nse_indices import (
    NseIndexSource,
    canonical_index_name,
    index_url,
    parse_index_file,
)
from swing_edge.infrastructure.market_data.raw_cache import RawCache
from tests.conftest import FIXTURES

DAY = date(2015, 1, 2)
INDEX_RAW = (FIXTURES / "indices_20150102.csv").read_bytes()
MTO_RAW = (FIXTURES / "mto_20150102.DAT").read_bytes()
CLOCK = FixedClock(datetime(2026, 12, 12, tzinfo=UTC))


class OneFile:
    def __init__(self, url: str, payload: bytes) -> None:
        self.url, self.payload = url, payload

    def get(self, url: str) -> bytes | None:
        return self.payload if url == self.url else None


@pytest.mark.parametrize(
    ("raw", "canonical"),
    [
        ("CNX Nifty", NIFTY_50),
        ("Nifty 50", NIFTY_50),
        ("CNX 200", NIFTY_200),
        ("CNX Bank", "NIFTY BANK"),
        ("NIFTY  Midcap 50", "NIFTY MIDCAP 50"),
        ("CNX Nifty Junior", "NIFTY NEXT 50"),
        ("India VIX", INDIA_VIX),
    ],
)
def test_canonical_index_name(raw: str, canonical: str) -> None:
    assert canonical_index_name(raw) == canonical


def test_parse_index_file_dedupes_and_skips_broken() -> None:
    bars = {b.index_name: b for b in parse_index_file(INDEX_RAW, DAY)}
    assert set(bars) == {NIFTY_50, NIFTY_200, "NIFTY BANK", INDIA_VIX}
    assert bars[NIFTY_50].close == 8395.45
    assert bars[INDIA_VIX].low == 13.4825


def test_index_file_wrong_date_or_header() -> None:
    with pytest.raises(DataSourceError, match="dated"):
        parse_index_file(INDEX_RAW, date(2015, 1, 1))
    with pytest.raises(DataSourceError, match="header"):
        parse_index_file(b"a,b\n1,2\n", DAY)


def test_parse_mto_keeps_eq_valid_rows() -> None:
    records = {r.symbol: r for r in parse_mto(MTO_RAW, DAY)}
    assert set(records) == {"20MICRONS", "RELIANCE"}  # BE and impossible BADCO dropped
    rel = records["RELIANCE"]
    assert (rel.traded_qty, rel.deliverable_qty, rel.delivery_pct) == (1675827, 1048543, 62.57)


def test_mto_wrong_date_or_missing_date() -> None:
    with pytest.raises(DataSourceError, match="dated"):
        parse_mto(MTO_RAW, date(2015, 1, 1))
    with pytest.raises(DataSourceError, match="no trade date"):
        parse_mto(b"20,1,ABC,EQ,1,1,100.00\n", DAY)


def test_sources_fetch_through_cache(tmp_path: Path) -> None:
    cache = RawCache(tmp_path)
    indices = NseIndexSource(OneFile(index_url(DAY), INDEX_RAW), cache, CLOCK)
    delivery = NseDeliverySource(OneFile(delivery_url(DAY), MTO_RAW), cache, CLOCK)
    assert len(indices.bars_for(DAY) or []) == 4
    assert len(delivery.delivery_for(DAY) or []) == 2
    assert indices.bars_for(date(2015, 1, 3)) is None
    assert delivery.delivery_for(date(2015, 1, 3)) is None
    assert index_url(DAY).endswith("ind_close_all_02012015.csv")
    assert delivery_url(DAY).endswith("MTO_02012015.DAT")


def test_mto_misspelled_trade_date_uses_header_record() -> None:
    raw = MTO_RAW.replace(b"Trade Date <", b"rade Date <")  # real NSE typo (e.g. 2017-03-30)
    assert {r.symbol for r in parse_mto(raw, DAY)} == {"20MICRONS", "RELIANCE"}
