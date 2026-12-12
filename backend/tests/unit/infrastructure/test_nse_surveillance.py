import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from swing_edge.core.clock import FixedClock
from swing_edge.core.errors import DataSourceError
from swing_edge.infrastructure.market_data.nse_surveillance import (
    ASM_URL,
    GSM_URL,
    NseBanSource,
    NseSurveillanceSource,
    ban_url,
    parse_ban_file,
    parse_surveillance,
)
from swing_edge.infrastructure.market_data.raw_cache import RawCache

D = date(2018, 1, 2)
BAN = b"Securities in Ban For Trade Date 02-JAN-2018: \n1,HDIL\n2,JPASSOCIAT\n"
NIL = b"Securities in Ban For Trade Date 02-JAN-2015: NIL\n"
ASM = json.dumps(
    {
        "longterm": {
            "data": [
                {"symbol": "AAATECH", "asmSurvIndicator": "Stage I"},
                {"symbol": "bad sym", "asmSurvIndicator": "Stage I"},
            ]
        },
        "shortterm": {"data": [{"symbol": "XYZ", "asmSurvIndicator": "Stage II"}]},
    }
).encode()
GSM = json.dumps([{"symbol": "AGSTRA", "gsmStage": "LXII"}]).encode()


def test_parse_ban_file() -> None:
    assert [e.symbol for e in parse_ban_file(BAN, D)] == ["HDIL", "JPASSOCIAT"]
    assert parse_ban_file(NIL, date(2015, 1, 2)) == []
    with pytest.raises(DataSourceError, match="dated"):
        parse_ban_file(BAN, date(2018, 1, 3))
    with pytest.raises(DataSourceError, match="header"):
        parse_ban_file(b"1,ABC\n", D)


def test_ban_source(tmp_path: Path) -> None:
    class Fetcher:
        def get(self, url: str) -> bytes | None:
            return BAN if url == ban_url(D) else None

    source = NseBanSource(
        Fetcher(), RawCache(tmp_path), FixedClock(datetime(2026, 12, 12, tzinfo=UTC))
    )
    assert len(source.bans_for(D) or []) == 2
    assert source.bans_for(date(2018, 1, 6)) is None


def test_parse_surveillance() -> None:
    entries = parse_surveillance(ASM, GSM, D)
    assert [(e.symbol, e.measure) for e in entries] == [
        ("AAATECH", "longterm ASM Stage I"),
        ("AGSTRA", "GSM Stage LXII"),
        ("XYZ", "shortterm ASM Stage II"),
    ]
    assert parse_surveillance(b"[]", b"{}", D) == []
    with pytest.raises(DataSourceError):
        parse_surveillance(b"<html>", GSM, D)


def test_surveillance_source() -> None:
    class Fetcher:
        def __init__(self, gsm: bytes | None) -> None:
            self.gsm = gsm

        def get(self, url: str) -> bytes | None:
            return ASM if url == ASM_URL else self.gsm if url == GSM_URL else None

    assert len(NseSurveillanceSource(Fetcher(GSM)).entries_on(D)) == 3
    with pytest.raises(DataSourceError, match="not found"):
        NseSurveillanceSource(Fetcher(None)).entries_on(D)
