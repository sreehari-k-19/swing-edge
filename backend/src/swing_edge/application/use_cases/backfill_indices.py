"""Use case: fill index days that NSE's archive lacks from a backup source.

Only days that have stock prices but no bar for the index are filled; NSE values are
never overwritten. Run it after NSE's own index download, never before.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from swing_edge.application.ports.market_data import IndexBackupSource
from swing_edge.application.ports.repositories import IndexRepository, PriceRepository
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class BackfillReport:
    filled: dict[str, int]
    still_missing: dict[str, tuple[date, ...]]
    failed: tuple[str, ...]


def backfill_indices(
    backup: IndexBackupSource,
    indices: IndexRepository,
    prices: PriceRepository,
    names: Sequence[str],
    *,
    start: date,
    end: date,
) -> BackfillReport:
    trading_days = prices.trade_dates(start, end)
    filled: dict[str, int] = {}
    still: dict[str, tuple[date, ...]] = {}
    failed: list[str] = []
    for name in names:
        have = {b.trade_date for b in indices.get_bars(name, start, end)}
        missing = sorted(trading_days - have)
        if not missing:
            filled[name], still[name] = 0, ()
            continue
        try:
            bars = backup.bars_between(name, missing[0], missing[-1])
        except DataSourceError as exc:
            log.error("index_backfill_failed", index=name, error=str(exc))
            failed.append(name)
            still[name] = tuple(missing)
            continue
        wanted = set(missing)
        new = [b for b in bars if b.trade_date in wanted]
        filled[name] = indices.upsert_bars(new)
        got = {b.trade_date for b in new}
        still[name] = tuple(d for d in missing if d not in got)
        log.info("index_backfill", index=name, filled=filled[name], still_missing=len(still[name]))
    return BackfillReport(filled, still, tuple(failed))
