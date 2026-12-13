from datetime import date

import pytest

from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.domain.market.flows import Deal, DealKind, DealSide, FiiDiiFlow, FlowCategory
from swing_edge.infrastructure.market_data.nse_flows import (
    DEAL_URLS,
    FII_DII_URL,
    NseFlowSource,
    parse_deals,
    parse_fii_dii,
)
from tests.conftest import FIXTURES

FII = (FIXTURES / "fiidii.json").read_bytes()
BULK = (FIXTURES / "bulk.csv").read_bytes()
DAY = date(2026, 12, 11)


def test_parse_fii_dii_real_sample() -> None:
    flows = {f.category: f for f in parse_fii_dii(FII)}
    assert flows[FlowCategory.FII].net_value == -444.45
    assert flows[FlowCategory.DII].buy_value == 15314.1
    assert flows[FlowCategory.DII].trade_date == DAY
    assert parse_fii_dii(b'[{"category": "OTHER"}]') == []
    with pytest.raises(DataSourceError):
        parse_fii_dii(b"<html>")
    with pytest.raises(DataSourceError, match="bad row"):
        parse_fii_dii(b'[{"category": "DII", "date": "x"}]')


def test_parse_deals_real_sample() -> None:
    deals = parse_deals(BULK + b"bad,row\n", DealKind.BULK)
    assert len(deals) == 3
    first = deals[0]
    assert (first.symbol, first.side, first.quantity, first.price) == (
        "AFIL",
        DealSide.BUY,
        6928762,
        9.63,
    )


def test_models_validate() -> None:
    with pytest.raises(InvalidModelError):
        FiiDiiFlow(DAY, FlowCategory.FII, -1.0, 0.0, 0.0)
    with pytest.raises(InvalidModelError):
        Deal(DAY, "ABC", DealKind.BLOCK, "X", DealSide.SELL, 0, 10.0)


def test_source() -> None:
    class Fetcher:
        def __init__(self, fii: bytes | None) -> None:
            self.fii = fii

        def get(self, url: str) -> bytes | None:
            if url == FII_DII_URL:
                return self.fii
            return BULK if url == DEAL_URLS[DealKind.BULK] else None

    source = NseFlowSource(Fetcher(FII))
    assert len(source.fii_dii()) == 2 and len(source.deals()) == 3
    with pytest.raises(DataSourceError, match="not found"):
        NseFlowSource(Fetcher(None)).fii_dii()
