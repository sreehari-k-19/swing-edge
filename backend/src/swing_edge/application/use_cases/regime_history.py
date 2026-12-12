"""Use case: market regime per day from stored NIFTY 50 and INDIA VIX bars."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from swing_edge.application.ports.repositories import IndexRepository
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, Regime
from swing_edge.domain.market.regime import SLOW_DMA, regime_series

# Calendar days loaded before `start` so the 200-day average is ready on day one.
WARM_UP = timedelta(days=SLOW_DMA * 2)


@dataclass(frozen=True, slots=True)
class RegimeHistory:
    by_day: dict[date, Regime | None]

    def counts(self) -> dict[str, int]:
        tally = Counter("none" if r is None else r.value for r in self.by_day.values())
        return dict(sorted(tally.items()))

    def latest(self) -> tuple[date, Regime | None] | None:
        if not self.by_day:
            return None
        day = max(self.by_day)
        return day, self.by_day[day]


def regime_history(indices: IndexRepository, start: date, end: date) -> RegimeHistory:
    """Regime for every NIFTY 50 trading day in [start, end]."""
    first = start - WARM_UP
    nifty = _closes(indices, NIFTY_50, first, end)
    vix = _closes(indices, INDIA_VIX, first, end)
    regimes = regime_series(nifty, vix)
    by_day: dict[date, Regime | None] = {}
    for day, value in zip(nifty.index, regimes.tolist(), strict=True):
        if start <= day <= end:
            by_day[day] = value
    return RegimeHistory(by_day)


def _closes(indices: IndexRepository, name: str, start: date, end: date) -> pd.Series:
    bars = indices.get_bars(name, start, end)
    return pd.Series([b.close for b in bars], index=[b.trade_date for b in bars], dtype=float)
