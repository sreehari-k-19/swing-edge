"""Use case: find splits and bonuses, store them, and write price adjustment factors.

Sources, by priority: manual CSV > NSE corporate actions > yfinance. yfinance is asked
only about a price gap that the first two do not explain.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from swing_edge.application.ports.market_data import SplitSource
from swing_edge.application.ports.repositories import CorporateActionRepository, PriceRepository
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.market.adjustment import (
    CorporateAction,
    GapSuspect,
    adjustment_segments,
    explaining,
    find_split_gaps,
    reconcile,
)
from swing_edge.domain.market.models import Candle

PROGRESS_EVERY = 200

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class AdjustReport:
    symbols: int
    actions: int
    unexplained: tuple[GapSuspect, ...]
    source_failures: tuple[str, ...]


def adjust_prices(
    prices: PriceRepository,
    actions_repo: CorporateActionRepository,
    known: Sequence[CorporateAction],
    fallback: SplitSource,
    only: Sequence[str] | None = None,
) -> AdjustReport:
    """Rebuild actions and factors for every symbol (or just `only`).

    `known` holds manual and exchange actions for all symbols.
    """
    by_symbol: dict[str, list[CorporateAction]] = defaultdict(list)
    for action in known:
        by_symbol[action.symbol].append(action)

    symbols = list(only) if only is not None else prices.symbols()
    total = 0
    unexplained: list[GapSuspect] = []
    failures: list[str] = []
    for i, symbol in enumerate(symbols, start=1):
        candles = prices.get_candles(symbol, date.min, date.max)
        accepted, gaps, failed = _resolve(symbol, candles, by_symbol[symbol], fallback)
        actions_repo.replace_for_symbol(symbol, accepted)
        prices.apply_adjustment(symbol, adjustment_segments(accepted))
        total += len(accepted)
        unexplained += gaps
        failures += [symbol] if failed else []
        if i % PROGRESS_EVERY == 0:
            log.info("adjust_progress", done=i, of=len(symbols), actions=total)

    log.info(
        "adjust_done",
        symbols=len(symbols),
        actions=total,
        unexplained=len(unexplained),
        source_failures=len(failures),
    )
    return AdjustReport(len(symbols), total, tuple(unexplained), tuple(failures))


def _resolve(
    symbol: str,
    candles: Sequence[Candle],
    known: list[CorporateAction],
    fallback: SplitSource,
) -> tuple[tuple[CorporateAction, ...], tuple[GapSuspect, ...], bool]:
    """Accepted actions, still-unexplained gaps, and whether the fallback failed."""
    if not candles:
        return (), (), False
    as_of = candles[-1].trade_date
    suspects = find_split_gaps(candles)
    result = reconcile(known, suspects, as_of)
    if not result.unexplained:
        return result.accepted, (), False
    try:
        extra = fallback.splits_for(symbol)
    except DataSourceError as exc:
        log.warning("split_fallback_failed", symbol=symbol, error=str(exc))
        return result.accepted, result.unexplained, True
    # Only actions that explain a remaining gap: a source may date the same split a day
    # apart from NSE, and adding it again would adjust twice.
    result = reconcile([*known, *explaining(extra, result.unexplained)], suspects, as_of)
    return result.accepted, result.unexplained, False
