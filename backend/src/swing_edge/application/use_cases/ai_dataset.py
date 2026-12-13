"""Use case: load the month-end training dataset for the re-ranker (Phase 2 step 4)."""

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from swing_edge.application.ports.repositories import (
    IndexRepository,
    PriceRepository,
    UniverseRepository,
)
from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.core.log import get_logger
from swing_edge.domain.ai.dataset import TOP_K, DatasetInputs, build_dataset
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50
from swing_edge.domain.portfolio.momentum import MomentumParams

WARM_UP = timedelta(days=420)  # 252 trading days + a month, for the 12-month features

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DatasetStores:
    prices: PriceRepository
    universe: UniverseRepository
    indices: IndexRepository


def load_dataset_inputs(stores: DatasetStores, start: date, end: date) -> DatasetInputs:
    """Adjusted prices of every stock in the universe in [start, end], plus market data."""
    members = stores.universe.members_between(start, end)
    symbols = sorted(set().union(*members.values())) if members else []
    first = start - WARM_UP
    closes: dict[str, pd.Series] = {}
    opens: dict[str, pd.Series] = {}
    for s in symbols:
        candles = stores.prices.get_candles(s, first, end, adjusted=True)
        if candles:
            days = [c.trade_date for c in candles]
            closes[s] = pd.Series([c.close for c in candles], index=days, dtype=float)
            opens[s] = pd.Series([c.open for c in candles], index=days, dtype=float)
    close_frame = pd.DataFrame(closes).sort_index()
    raw = stores.prices.load_frame(first, end)
    turnover = (
        raw[raw["symbol"].isin(closes)]
        .pivot_table(index="trade_date", columns="symbol", values="turnover")
        .reindex(index=close_frame.index, columns=close_frame.columns)
    )
    regimes = regime_history(stores.indices, first, end).by_day
    log.info("ai_dataset_inputs", symbols=len(closes), days=len(close_frame))
    return DatasetInputs(
        closes=close_frame,
        opens=pd.DataFrame(opens).reindex(index=close_frame.index, columns=close_frame.columns),
        turnover=turnover,
        universe=members,
        regime={d: (r.value if r is not None else None) for d, r in regimes.items()},
        vix=_index(stores.indices, INDIA_VIX, first, end),
        nifty=_index(stores.indices, NIFTY_50, first, end),
    )


def momentum_dataset(
    stores: DatasetStores, start: date, end: date, params: MomentumParams, top_k: int = TOP_K
) -> pd.DataFrame:
    """Training rows for month-ends in [start, end] (see `domain/ai/dataset.py`)."""
    data = build_dataset(load_dataset_inputs(stores, start, end), params, top_k)
    return data[(data["as_of"] >= start) & (data["as_of"] <= end)].reset_index(drop=True)


def _index(indices: IndexRepository, name: str, start: date, end: date) -> pd.Series:
    bars = indices.get_bars(name, start, end)
    return pd.Series([b.close for b in bars], index=[b.trade_date for b in bars], dtype=float)
