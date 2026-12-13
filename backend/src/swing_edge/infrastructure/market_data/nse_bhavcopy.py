"""NSE equity bhavcopy: download (cached) and parse both file formats.

NSE switched from the old `cmDDMONYYYYbhav.csv` format to UDiFF on 2024-07-08.
The format is detected from the CSV header, not the date, so either file works.
"""

import csv
import io
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from swing_edge.core.clock import Clock
from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.core.log import get_logger
from swing_edge.domain.market.models import Candle, Symbol
from swing_edge.infrastructure.market_data.archive_file import DailyArchiveFile
from swing_edge.infrastructure.market_data.http import FileFetcher
from swing_edge.infrastructure.market_data.raw_cache import RawCache

KIND = "bhavcopy"
UDIFF_START = date(2024, 7, 8)
# Only the normal rolling series. BE/BZ (trade-to-trade) fail Gate 2 anyway.
ALLOWED_SERIES = frozenset({"EQ"})
# Real files are ~1-2 MB unzipped; anything far bigger is not a bhavcopy.
MAX_UNZIPPED_BYTES = 50_000_000

_ARCHIVE = "https://nsearchives.nseindia.com"

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class _Columns:
    date: str
    date_formats: tuple[str, ...]
    symbol: str
    series: str
    open: str
    high: str
    low: str
    close: str
    volume: str
    turnover: str


_OLD = _Columns(
    "TIMESTAMP", ("%d-%b-%Y", "%d-%b-%y"), "SYMBOL", "SERIES", "OPEN", "HIGH", "LOW", "CLOSE",
    "TOTTRDQTY", "TOTTRDVAL",
)  # fmt: skip
_UDIFF = _Columns(
    "TradDt", ("%Y-%m-%d",), "TckrSymb", "SctySrs", "OpnPric", "HghPric", "LwPric", "ClsPric",
    "TtlTradgVol", "TtlTrfVal",
)  # fmt: skip


def bhavcopy_url(day: date) -> str:
    if day >= UDIFF_START:
        return f"{_ARCHIVE}/content/cm/BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
    month = day.strftime("%b").upper()
    folder = f"{_ARCHIVE}/content/historical/EQUITIES/{day.year}/{month}"
    return f"{folder}/cm{day:%d}{month}{day.year}bhav.csv.zip"


class NseBhavcopySource:
    """`BhavcopySource` backed by the NSE archive, with a raw-file cache."""

    def __init__(self, fetcher: FileFetcher, cache: RawCache, clock: Clock) -> None:
        self._file = DailyArchiveFile(
            fetcher, cache, clock, kind=KIND, suffix=".csv.zip", url_for=bhavcopy_url
        )

    def candles_for(self, day: date) -> list[Candle] | None:
        return self._file.parsed(day, parse_bhavcopy)


def parse_bhavcopy(zip_bytes: bytes, day: date) -> list[Candle]:
    """EQ-series candles from a zipped bhavcopy of either format."""
    reader = csv.DictReader(io.StringIO(_unzip_single(zip_bytes)))
    header = reader.fieldnames or []
    cols = _UDIFF if _UDIFF.symbol in header else _OLD
    if cols.symbol not in header:
        raise DataSourceError(f"{day}: unknown bhavcopy header {header[:5]}")

    candles: list[Candle] = []
    skipped = 0
    for row in reader:
        if row[cols.series].strip() not in ALLOWED_SERIES:
            continue
        _check_date(row, cols, day)
        try:
            candles.append(_to_candle(row, cols, day))
        except (InvalidModelError, ValueError):
            skipped += 1
    if skipped:
        log.info("bhavcopy_rows_skipped", day=str(day), skipped=skipped)
    return candles


def _unzip_single(zip_bytes: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
            members = [m for m in archive.infolist() if m.filename.lower().endswith(".csv")]
            if len(members) != 1:
                raise DataSourceError(f"expected one CSV in zip, found {len(members)}")
            if members[0].file_size > MAX_UNZIPPED_BYTES:
                raise DataSourceError(f"CSV too large: {members[0].file_size} bytes")
            return archive.read(members[0]).decode("utf-8-sig")
    except zipfile.BadZipFile as exc:
        raise DataSourceError("not a valid zip file") from exc


def _check_date(row: Mapping[str, str], cols: _Columns, day: date) -> None:
    file_day = _parse_file_date(row[cols.date].strip(), cols.date_formats)
    if file_day != day:
        raise DataSourceError(f"file for {day} contains rows dated {file_day}")


def _parse_file_date(text: str, formats: tuple[str, ...]) -> date:
    """NSE is not consistent: old files use 10-JUL-2020 and, on some days, 13-Jul-20."""
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date()  # noqa: DTZ007 - a calendar date
        except ValueError:
            continue
    raise DataSourceError(f"unrecognised date {text!r} in bhavcopy")


def _to_candle(row: Mapping[str, str], cols: _Columns, day: date) -> Candle:
    return Candle(
        symbol=row[cols.symbol].strip(),
        trade_date=day,
        open=float(row[cols.open]),
        high=float(row[cols.high]),
        low=float(row[cols.low]),
        close=float(row[cols.close]),
        volume=int(float(row[cols.volume])),
        turnover=float(row[cols.turnover]),
    )


def parse_bhavcopy_isins(zip_bytes: bytes) -> dict[str, str]:
    """Symbol -> ISIN for EQ-series rows of a bhavcopy of either format."""
    reader = csv.DictReader(io.StringIO(_unzip_single(zip_bytes)))
    header = reader.fieldnames or []
    cols = _UDIFF if _UDIFF.symbol in header else _OLD
    out: dict[str, str] = {}
    for row in reader:
        if row.get(cols.series, "").strip() in ALLOWED_SERIES and row.get("ISIN"):
            out[row[cols.symbol].strip()] = row["ISIN"].strip()
    return out


class CachedBhavcopySymbols:
    """`SymbolSource` reading ISINs from bhavcopy files already in the raw cache (no network)."""

    def __init__(self, cache_root: Path) -> None:
        self._dir = cache_root / KIND

    def symbols(self) -> list[Symbol]:
        latest: dict[str, str] = {}
        for path in sorted(self._dir.glob("*/*.csv.zip")):  # oldest first: newest ISIN wins
            try:
                latest.update(parse_bhavcopy_isins(path.read_bytes()))
            except DataSourceError:
                continue
        out = []
        for ticker, isin in sorted(latest.items()):
            try:
                out.append(Symbol(ticker, isin=isin))
            except InvalidModelError:
                continue
        return out
