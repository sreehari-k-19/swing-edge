"""Use case: save today's ASM/GSM surveillance lists (daily job; no history exists)."""

from datetime import date

from swing_edge.application.ports.market_data import SurveillanceSource
from swing_edge.application.ports.repositories import SurveillanceRepository
from swing_edge.core.log import get_logger

log = get_logger(__name__)


def snapshot_surveillance(
    source: SurveillanceSource, repo: SurveillanceRepository, as_of: date
) -> int:
    """Replace the snapshot for `as_of`; returns entries saved. Errors propagate."""
    saved = repo.replace_day(as_of, source.entries_on(as_of))
    log.info("surveillance_snapshot", as_of=str(as_of), entries=saved)
    return saved
