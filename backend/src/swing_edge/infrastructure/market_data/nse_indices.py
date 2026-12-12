"""NSE daily close of all indices (`ind_close_all_DDMMYYYY.csv`), including India VIX.

Index names changed over the years (e.g. "CNX Nifty" became "Nifty 50"); every name is
mapped to one canonical upper-case name so history stays continuous.
"""

import csv
import io
from datetime import date, datetime

from swing_edge.core.clock import Clock
from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.core.log import get_logger
from swing_edge.domain.market.models import IndexBar
from swing_edge.infrastructure.market_data.archive_file import DailyArchiveFile
from swing_edge.infrastructure.market_data.http import FileFetcher
from swing_edge.infrastructure.market_data.raw_cache import RawCache

KIND = "indices"
_ALIASES = {
    "CNX NIFTY": "NIFTY 50",
    "S&P CNX NIFTY": "NIFTY 50",
    "CNX NIFTY JUNIOR": "NIFTY NEXT 50",
    "NIFTY JUNIOR": "NIFTY NEXT 50",
}
_OLD_PREFIXES = ("S&P CNX ", "CNX ")

log = get_logger(__name__)


def index_url(day: date) -> str:
    return f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{day:%d%m%Y}.csv"


def canonical_index_name(raw: str) -> str:
    """'CNX Bank' -> 'NIFTY BANK', 'Nifty 50' -> 'NIFTY 50', 'India VIX' -> 'INDIA VIX'."""
    name = " ".join(raw.split()).upper()
    if name in _ALIASES:
        return _ALIASES[name]
    for prefix in _OLD_PREFIXES:
        if name.startswith(prefix):
            return "NIFTY " + name.removeprefix(prefix)
    return name


class NseIndexSource:
    """`IndexSource` backed by the NSE archive."""

    def __init__(self, fetcher: FileFetcher, cache: RawCache, clock: Clock) -> None:
        self._file = DailyArchiveFile(
            fetcher, cache, clock, kind=KIND, suffix=".csv", url_for=index_url
        )

    def bars_for(self, day: date) -> list[IndexBar] | None:
        raw = self._file.raw(day)
        return None if raw is None else parse_index_file(raw, day)


def parse_index_file(raw: bytes, day: date) -> list[IndexBar]:
    """One bar per canonical index name; rows with missing values are skipped."""
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if "Index Name" not in (reader.fieldnames or []):
        raise DataSourceError(f"{day}: unknown index file header")
    bars: dict[str, IndexBar] = {}
    skipped = 0
    for row in reader:
        file_day = datetime.strptime(row["Index Date"].strip(), "%d-%m-%Y").date()  # noqa: DTZ007
        if file_day != day:
            raise DataSourceError(f"index file for {day} contains rows dated {file_day}")
        name = canonical_index_name(row["Index Name"])
        if name in bars:
            continue
        try:
            bars[name] = IndexBar(
                name,
                day,
                float(row["Open Index Value"]),
                float(row["High Index Value"]),
                float(row["Low Index Value"]),
                float(row["Closing Index Value"]),
            )
        except (InvalidModelError, ValueError):
            skipped += 1
    if skipped:
        log.debug("index_rows_skipped", day=str(day), skipped=skipped)
    return list(bars.values())
