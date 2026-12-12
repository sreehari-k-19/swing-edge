"""F&O ban list (daily archive file, history from 2015) and ASM/GSM lists (current only)."""

import json
import re
from datetime import date, datetime
from typing import Any

from swing_edge.core.clock import Clock
from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.domain.signals.quality import BanEntry, SurveillanceEntry
from swing_edge.infrastructure.market_data.archive_file import DailyArchiveFile
from swing_edge.infrastructure.market_data.http import FileFetcher
from swing_edge.infrastructure.market_data.raw_cache import RawCache

BAN_KIND = "fno_ban"
_HEADER = re.compile(r"Ban For Trade Date\s+(\d{2}-[A-Z]{3}-\d{4})", re.IGNORECASE)
ASM_URL = "https://www.nseindia.in/api/reportASM"
GSM_URL = "https://www.nseindia.in/api/reportGSM"


def ban_url(day: date) -> str:
    return f"https://nsearchives.nseindia.com/archives/fo/sec_ban/fo_secban_{day:%d%m%Y}.csv"


def parse_ban_file(raw: bytes, day: date) -> list[BanEntry]:
    """`n,SYMBOL` lines after the dated header; `NIL` means no stock is banned."""
    text = raw.decode("utf-8", errors="replace")
    match = _HEADER.search(text)
    if match is None:
        raise DataSourceError(f"{day}: F&O ban file has no dated header")
    file_day = datetime.strptime(match.group(1).upper(), "%d-%b-%Y").date()  # noqa: DTZ007
    if file_day != day:
        raise DataSourceError(f"F&O ban file for {day} is dated {file_day}")
    entries = []
    for line in text.splitlines()[1:]:
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0].isdigit():  # noqa: PLR2004 - "n,SYMBOL"
            entries.append(BanEntry(day, parts[1].upper()))
    return entries


class NseBanSource:
    """Daily F&O ban list from the NSE archive."""

    def __init__(self, fetcher: FileFetcher, cache: RawCache, clock: Clock) -> None:
        self._file = DailyArchiveFile(
            fetcher, cache, clock, kind=BAN_KIND, suffix=".csv", url_for=ban_url
        )

    def bans_for(self, day: date) -> list[BanEntry] | None:
        return self._file.parsed(day, parse_ban_file)


def parse_surveillance(asm_raw: bytes, gsm_raw: bytes, as_of: date) -> list[SurveillanceEntry]:
    """ASM (long and short term) and GSM lists, one entry per symbol and measure."""
    try:
        asm, gsm = json.loads(asm_raw), json.loads(gsm_raw)
    except json.JSONDecodeError as exc:
        raise DataSourceError("surveillance lists: not JSON") from exc
    rows: list[tuple[Any, str]] = []
    if isinstance(asm, dict):
        for term in ("longterm", "shortterm"):
            block = asm.get(term)
            for r in block.get("data", []) if isinstance(block, dict) else []:
                rows.append(
                    (r.get("symbol"), f"{term} ASM {r.get('asmSurvIndicator', '')}".strip())
                )
    if isinstance(gsm, list):
        rows += [(r.get("symbol"), f"GSM Stage {r.get('gsmStage', '')}".strip()) for r in gsm]
    entries: dict[tuple[str, str], SurveillanceEntry] = {}
    for symbol, measure in rows:
        try:
            entry = SurveillanceEntry(as_of, str(symbol).strip(), measure)
        except InvalidModelError:
            continue
        entries[(entry.symbol, entry.measure)] = entry
    return sorted(entries.values(), key=lambda e: (e.symbol, e.measure))


class NseSurveillanceSource:
    """Today's ASM and GSM lists (no history exists; collect daily)."""

    def __init__(self, fetcher: FileFetcher) -> None:
        self._fetcher = fetcher

    def entries_on(self, as_of: date) -> list[SurveillanceEntry]:
        asm, gsm = self._fetcher.get(ASM_URL), self._fetcher.get(GSM_URL)
        if asm is None or gsm is None:
            raise DataSourceError("surveillance lists not found")
        return parse_surveillance(asm, gsm, as_of)
