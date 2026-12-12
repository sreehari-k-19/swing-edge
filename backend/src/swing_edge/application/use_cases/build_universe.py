"""Use case: compute and store the point-in-time universe, one year at a time."""

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

from swing_edge.application.ports.repositories import (
    PriceRepository,
    SymbolRepository,
    UniverseRepository,
)
from swing_edge.core.log import get_logger
from swing_edge.domain.market.models import is_equity_isin
from swing_edge.domain.market.universe import TURNOVER_WINDOW_DAYS, eligible_universe

# Calendar days of history loaded before each chunk so the rolling window is full.
# 20 market days is about 4 calendar weeks; double it for holidays.
WARM_UP = timedelta(days=TURNOVER_WINDOW_DAYS * 3)

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class UniverseReport:
    days: int
    rows: int
    min_members: int
    median_members: float
    max_members: int


def build_universe(
    prices: PriceRepository,
    universe: UniverseRepository,
    symbols: SymbolRepository,
    start: date,
    end: date,
) -> UniverseReport:
    """Rebuild universe members for every market day in [start, end].

    Only company shares: symbols whose known ISIN is not an equity ISIN (ETFs, fund units)
    are excluded. Symbols with no stored ISIN are kept.
    """
    excluded = {t for t, isin in symbols.isins().items() if isin and not is_equity_isin(isin)}
    rows = 0
    for chunk_start, chunk_end in _year_chunks(start, end):
        frame = prices.load_frame(chunk_start - WARM_UP, chunk_end)
        frame = frame[~frame["symbol"].isin(excluded)]
        members = eligible_universe(frame)
        in_chunk = members[
            (members["trade_date"] >= chunk_start) & (members["trade_date"] <= chunk_end)
        ]
        rows += universe.replace_range(chunk_start, chunk_end, in_chunk)
        log.info("universe_chunk", start=str(chunk_start), end=str(chunk_end), rows=len(in_chunk))

    counts = list(universe.daily_counts(start, end).values())
    report = UniverseReport(
        days=len(counts),
        rows=rows,
        min_members=min(counts, default=0),
        median_members=median(counts) if counts else 0.0,
        max_members=max(counts, default=0),
    )
    log.info("universe_done", **{k: getattr(report, k) for k in report.__slots__})
    return report


def _year_chunks(start: date, end: date) -> list[tuple[date, date]]:
    chunks = []
    chunk_start = start
    while chunk_start <= end:
        chunk_end = min(date(chunk_start.year, 12, 31), end)
        chunks.append((chunk_start, chunk_end))
        chunk_start = chunk_end + timedelta(days=1)
    return chunks
