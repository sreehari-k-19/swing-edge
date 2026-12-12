"""Use cases: load daily NSE datasets (prices, indices, delivery) for a date range."""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from swing_edge.application.ports.market_data import (
    BanSource,
    BhavcopySource,
    DeliverySource,
    IndexSource,
)
from swing_edge.application.ports.repositories import (
    BanRepository,
    DeliveryRepository,
    IndexRepository,
    PriceRepository,
)
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger

PROGRESS_EVERY_DAYS = 50

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class IngestReport:
    dataset: str
    loaded: tuple[date, ...]
    already_present: int
    no_file: int
    failed: tuple[date, ...]
    rows: int

    @property
    def ok(self) -> bool:
        return not self.failed


def ingest_daily[T](
    dataset: str,
    fetch: Callable[[date], Sequence[T] | None],
    save: Callable[[Sequence[T]], int],
    *,
    already_have: set[date],
    start: date,
    end: date,
) -> IngestReport:
    """Fetch every calendar day in [start, end] not already stored.

    Every day is tried, weekends included: NSE sometimes trades on a Saturday
    (budget day) or a Sunday (Muhurat). Sources cache "no file" answers.
    A failed day is reported and skipped, never guessed.
    """
    loaded: list[date] = []
    failed: list[date] = []
    no_file = rows = 0
    for i, day in enumerate(_days(start, end), start=1):
        if day in already_have:
            continue
        try:
            items = fetch(day)
        except DataSourceError as exc:
            log.error("ingest_failed", dataset=dataset, day=str(day), error=str(exc))
            failed.append(day)
            continue
        if items is None:
            no_file += 1
        else:
            rows += save(items)
            loaded.append(day)
        if i % PROGRESS_EVERY_DAYS == 0:
            log.info("ingest_progress", dataset=dataset, day=str(day), loaded=len(loaded))

    report = IngestReport(dataset, tuple(loaded), len(already_have), no_file, tuple(failed), rows)
    log.info(
        "ingest_done",
        dataset=dataset,
        loaded=len(loaded),
        already_present=len(already_have),
        no_file=no_file,
        failed=len(failed),
        rows=rows,
    )
    return report


def ingest_bhavcopy(
    source: BhavcopySource, prices: PriceRepository, start: date, end: date
) -> IngestReport:
    have = prices.trade_dates(start, end)
    return ingest_daily(
        "prices", source.candles_for, prices.upsert_candles, already_have=have, start=start, end=end
    )


def ingest_indices(
    source: IndexSource, indices: IndexRepository, start: date, end: date
) -> IngestReport:
    have = indices.trade_dates(start, end)
    return ingest_daily(
        "indices", source.bars_for, indices.upsert_bars, already_have=have, start=start, end=end
    )


def ingest_delivery(
    source: DeliverySource, delivery: DeliveryRepository, start: date, end: date
) -> IngestReport:
    have = delivery.trade_dates(start, end)
    return ingest_daily(
        "delivery",
        source.delivery_for,
        delivery.upsert_delivery,
        already_have=have,
        start=start,
        end=end,
    )


def ingest_bans(source: BanSource, bans: BanRepository, start: date, end: date) -> IngestReport:
    have = bans.trade_dates(start, end)
    return ingest_daily(
        "fno_ban", source.bans_for, bans.upsert_bans, already_have=have, start=start, end=end
    )


def _days(start: date, end: date) -> Iterator[date]:
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)
