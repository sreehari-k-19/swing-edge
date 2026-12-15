"""Compare a stock's fundamentals with its sector's median. Pure, info only.

Never a signal: it only shows where strong price momentum and weak results disagree
(docs/phase-compare-and-steal.md, C4).
"""

import statistics
from collections.abc import Sequence
from dataclasses import dataclass

from swing_edge.domain.market.fundamentals import FundamentalsSnapshot

MIN_PEERS = 3  # a median of fewer sector peers means little

# key, label, higher is better
METRICS: tuple[tuple[str, str, bool], ...] = (
    ("roe_pct", "ROE", True),
    ("sales_growth_pct", "sales growth", True),
    ("profit_growth_pct", "profit growth", True),
    ("debt_to_equity", "debt", False),
    ("promoter_pledge_pct", "promoter pledge", False),
)


@dataclass(frozen=True, slots=True)
class PeerMetric:
    key: str
    label: str
    value: float
    median: float  # of the other stocks in the sector
    peers: int
    better: bool  # at least as good as the sector median


def compare_to_peers(
    stock: FundamentalsSnapshot, sector: Sequence[FundamentalsSnapshot]
) -> list[PeerMetric]:
    """One row per metric where the stock and at least MIN_PEERS others have a value."""
    others = [s for s in sector if s.symbol != stock.symbol]
    out: list[PeerMetric] = []
    for key, label, higher_is_better in METRICS:
        value = getattr(stock, key)
        peer_values = [v for v in (getattr(s, key) for s in others) if v is not None]
        if value is None or len(peer_values) < MIN_PEERS:
            continue
        median = statistics.median(peer_values)
        better = value >= median if higher_is_better else value <= median
        out.append(PeerMetric(key, label, value, median, len(peer_values), better))
    return out


def contradiction_line(metrics: Sequence[PeerMetric]) -> str | None:
    """Plain line when a momentum pick is weaker than its sector peers; None if it is not."""
    weaker = [m.label for m in metrics if not m.better]
    if not weaker:
        return None
    return f"Strong price momentum, but weaker than sector peers on: {', '.join(weaker)}."
