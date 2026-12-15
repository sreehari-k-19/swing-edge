"""Use case: each card stock against its sector's median (C4). Read only, info only."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from swing_edge.application.ports.repositories import FundamentalsRepository
from swing_edge.domain.market.peers import PeerMetric, compare_to_peers, contradiction_line


@dataclass(frozen=True, slots=True)
class PeerView:
    symbol: str
    sector: str
    metrics: tuple[PeerMetric, ...]
    contradiction: str | None  # momentum is strong, but results lag the sector


def peer_views(
    symbols: Iterable[str], fundamentals: FundamentalsRepository, day: date
) -> list[PeerView]:
    """One view per symbol with a known sector and enough peers; others are left out."""
    views = []
    for symbol in sorted(set(symbols)):
        snap = fundamentals.latest_known(symbol, day)
        if snap is None or not snap.sector:
            continue
        metrics = compare_to_peers(snap, fundamentals.sector_snapshots(snap.sector, day))
        if metrics:
            views.append(PeerView(symbol, snap.sector, tuple(metrics), contradiction_line(metrics)))
    return views
