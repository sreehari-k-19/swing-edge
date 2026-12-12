"""Fundamentals snapshots (spec: Gate 2; ADR 0003). Pure.

Each snapshot records what a source showed on `as_of`, so a series of weekly
snapshots is point-in-time history by construction.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from swing_edge.domain.market.models import validate_ticker


@dataclass(frozen=True, slots=True)
class FundamentalsSnapshot:
    """Percentages are in percent (12.5 = 12.5%). Missing values are None."""

    symbol: str
    as_of: date
    source: str
    roe_pct: float | None = None
    debt_to_equity: float | None = None
    sales_growth_pct: float | None = None
    profit_growth_pct: float | None = None
    promoter_pledge_pct: float | None = None
    sector: str | None = None
    industry: str | None = None

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)


def latest_known(
    snapshots: Iterable[FundamentalsSnapshot], symbol: str, day: date
) -> FundamentalsSnapshot | None:
    """The newest snapshot of `symbol` taken on or before `day` (no look-ahead)."""
    known = [s for s in snapshots if s.symbol == symbol and s.as_of <= day]
    return max(known, key=lambda s: s.as_of, default=None)
