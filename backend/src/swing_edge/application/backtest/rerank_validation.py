"""Gate AI-1 walk-forward: plain momentum vs LightGBM-re-ranked momentum (Phase 2 step 5).

For each test year: train on the 3 years before (purged), predict the test year's
month-ends, run both portfolios on the same days with the same costs, chain the years.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date

import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.momentum import MomentumConfig
from swing_edge.application.backtest.momentum_validation import run_on
from swing_edge.application.backtest.walk_forward import _windows
from swing_edge.application.ports.models import RankerFactory
from swing_edge.core.log import get_logger
from swing_edge.domain.ai.dataset import FEATURES
from swing_edge.domain.ai.ranker import (
    RankerParams,
    rerank_order,
    training_rows,
    training_target,
)

MIN_TRAIN_ROWS = 300  # below this a year is not re-ranked (plain momentum kept)

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RerankYear:
    year: int
    train_rows: int
    plain_return: float
    rerank_return: float


@dataclass(frozen=True, slots=True)
class RerankResult:
    plain: pd.Series  # chained out-of-sample equity
    rerank: pd.Series
    years: tuple[RerankYear, ...]


def year_orders(
    dataset: pd.DataFrame, factory: RankerFactory, params: RankerParams, year: int
) -> tuple[dict[date, list[str]], int]:
    """Model order of each month-end in `year`, trained only on earlier, purged rows."""
    train = training_rows(dataset, date(year, 1, 1))
    if len(train) < MIN_TRAIN_ROWS:
        log.warning("rerank_skipped_year", year=year, rows=len(train))
        return {}, len(train)
    model = factory(params)
    model.fit(train[list(FEATURES)], training_target(train))
    test = dataset[[d.year == year for d in dataset["as_of"]]].sort_values(
        ["as_of", "momentum_rank"]
    )
    if test.empty:
        return {}, len(train)
    test = test.assign(pred=model.predict(test[list(FEATURES)]))
    orders: dict[date, list[str]] = {}
    for as_of, rows in test.groupby("as_of"):
        preds = dict(zip(rows["symbol"].astype(str), rows["pred"].astype(float), strict=True))
        orders[pd.Timestamp(str(as_of)).date()] = rerank_order(preds)
    return orders, len(train)


def rerank_walk_forward(
    data: BacktestData,
    dataset: pd.DataFrame,
    factory: RankerFactory,
    params: RankerParams,
    config: MomentumConfig,
) -> RerankResult:
    plain_pieces: list[pd.Series] = []
    rerank_pieces: list[pd.Series] = []
    years: list[RerankYear] = []
    levels = [float(config.capital)] * 2
    for _train, test in _windows(data.days):
        year = test[0].year
        orders, n = year_orders(dataset, factory, params, year)
        plain = run_on(data, config, test)
        reranked = run_on(data, replace(config, rerank=orders), test)
        for i, (eq, pieces) in enumerate(((plain, plain_pieces), (reranked, rerank_pieces))):
            scaled = eq / float(config.capital) * levels[i]
            levels[i] = float(scaled.iloc[-1])
            pieces.append(scaled)
        years.append(RerankYear(year, n, _ret(plain), _ret(reranked)))
    return RerankResult(_chain(plain_pieces), _chain(rerank_pieces), tuple(years))


def better_years(result: RerankResult) -> tuple[int, int]:
    return sum(y.rerank_return > y.plain_return for y in result.years), len(result.years)


def _ret(equity: pd.Series) -> float:
    return float(equity.iloc[-1] / equity.iloc[0] - 1)


def _chain(pieces: list[pd.Series]) -> pd.Series:
    return pd.concat(pieces) if pieces else pd.Series(dtype=float)


def variant_results(
    data: BacktestData,
    dataset: pd.DataFrame,
    factory: RankerFactory,
    variants: Mapping[str, RankerParams],
    config: MomentumConfig,
) -> dict[str, RerankResult]:
    """Walk-forward for each ranker variant (the +/-20% stability check)."""
    return {
        name: rerank_walk_forward(data, dataset, factory, p, config) for name, p in variants.items()
    }
