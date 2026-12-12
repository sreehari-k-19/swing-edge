"""Use case: take today's fundamentals snapshot for a list of symbols (weekly job)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from swing_edge.application.ports.market_data import FundamentalsSource
from swing_edge.application.ports.repositories import FundamentalsRepository
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class SnapshotReport:
    saved: int
    empty: tuple[str, ...]
    failed: tuple[str, ...]


def snapshot_fundamentals(
    source: FundamentalsSource,
    repo: FundamentalsRepository,
    symbols: Sequence[str],
    as_of: date,
) -> SnapshotReport:
    """One snapshot per symbol; failures and empty answers are reported, not fatal."""
    snaps: list[FundamentalsSnapshot] = []
    empty: list[str] = []
    failed: list[str] = []
    for symbol in symbols:
        try:
            snap = source.snapshot(symbol, as_of)
        except DataSourceError as exc:
            log.warning("fundamentals_failed", symbol=symbol, error=str(exc))
            failed.append(symbol)
            continue
        if snap is None:
            empty.append(symbol)
        else:
            snaps.append(snap)
    saved = repo.upsert_snapshots(snaps)
    log.info("fundamentals_done", saved=saved, empty=len(empty), failed=len(failed))
    return SnapshotReport(saved, tuple(empty), tuple(failed))
