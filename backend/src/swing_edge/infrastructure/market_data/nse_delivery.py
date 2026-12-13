"""NSE security-wise delivery position (`MTO_DDMMYYYY.DAT`).

Data lines start with record type 20:
`20,<sr>,<symbol>,<series>,<traded qty>,<deliverable qty>,<delivery %>`
"""

import re
from datetime import date, datetime

from swing_edge.core.clock import Clock
from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.core.log import get_logger
from swing_edge.domain.market.models import DeliveryRecord
from swing_edge.infrastructure.market_data.archive_file import DailyArchiveFile
from swing_edge.infrastructure.market_data.http import FileFetcher
from swing_edge.infrastructure.market_data.raw_cache import RawCache

KIND = "delivery"
ALLOWED_SERIES = frozenset({"EQ"})
_DATA_RECORD = "20"
_FIELDS = 7
_TRADE_DATE = re.compile(r"Trade Date <(\d{2}-[A-Z]{3}-\d{4})>")
# Header record "10,MTO,DDMMYYYY,...": preferred, since some files misspell "Trade Date".
_HEADER_DATE = re.compile(r"^10,MTO,(\d{8}),", re.MULTILINE)

log = get_logger(__name__)


def delivery_url(day: date) -> str:
    return f"https://archives.nseindia.com/archives/equities/mto/MTO_{day:%d%m%Y}.DAT"


class NseDeliverySource:
    """`DeliverySource` backed by the NSE archive."""

    def __init__(self, fetcher: FileFetcher, cache: RawCache, clock: Clock) -> None:
        self._file = DailyArchiveFile(
            fetcher, cache, clock, kind=KIND, suffix=".DAT", url_for=delivery_url
        )

    def delivery_for(self, day: date) -> list[DeliveryRecord] | None:
        return self._file.parsed(day, parse_mto)


def parse_mto(raw: bytes, day: date) -> list[DeliveryRecord]:
    text = raw.decode("utf-8", errors="replace")
    header = _HEADER_DATE.search(text)
    match = _TRADE_DATE.search(text)
    if header is not None:
        file_day = datetime.strptime(header.group(1), "%d%m%Y").date()  # noqa: DTZ007
    elif match is not None:
        file_day = datetime.strptime(match.group(1), "%d-%b-%Y").date()  # noqa: DTZ007
    else:
        raise DataSourceError(f"{day}: MTO file has no trade date line")
    if file_day != day:
        raise DataSourceError(f"MTO file for {day} is dated {file_day}")

    records = []
    skipped = 0
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != _FIELDS or parts[0] != _DATA_RECORD or parts[3] not in ALLOWED_SERIES:
            continue
        try:
            records.append(
                DeliveryRecord(parts[2], day, int(parts[4]), int(parts[5]), float(parts[6]))
            )
        except (InvalidModelError, ValueError):
            skipped += 1
    if skipped:
        log.debug("delivery_rows_skipped", day=str(day), skipped=skipped)
    return records
