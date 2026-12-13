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
    GapClass,
    GapSuspect,
    adjustment_segments,
    auto_action,
    classify_gap,
    explaining,
    find_split_gaps,
    gap_flows,
    reconcile,
)
from swing_edge.domain.market.models import Candle

PROGRESS_EVERY = 200

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class AdjustReport:
    symbols: int
    actions: int
    unexplained: tuple[GapSuspect, ...]  # UNCLEAR gaps: human review
    source_failures: tuple[str, ...]
    auto_adjusted: int = 0  # split-like gaps adjusted automatically
    crashes: int = 0  # crash-like gaps kept as real moves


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
    total = auto = crashes = 0
    unexplained: list[GapSuspect] = []
    failures: list[str] = []
    for i, symbol in enumerate(symbols, start=1):
        candles = prices.get_candles(symbol, date.min, date.max)
        accepted, gaps, failed = _resolve(symbol, candles, by_symbol[symbol], fallback)
        accepted, gaps, n_auto, n_crash = _auto_gaps(accepted, gaps, candles)
        auto += n_auto
        crashes += n_crash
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
        auto_adjusted=auto,
        crashes=crashes,
        source_failures=len(failures),
    )
    return AdjustReport(len(symbols), total, tuple(unexplained), tuple(failures), auto, crashes)


def _auto_gaps(
    accepted: tuple[CorporateAction, ...], gaps: tuple[GapSuspect, ...], candles: Sequence[Candle]
) -> tuple[tuple[CorporateAction, ...], tuple[GapSuspect, ...], int, int]:
    """Adjust split-like gaps, keep crash-like ones, return only unclear gaps for review."""
    added: list[CorporateAction] = []
    unclear: list[GapSuspect] = []
    crashes = 0
    for gap in gaps:
        kind = classify_gap(gap, gap_flows(candles, gap.ex_date))
        if kind is GapClass.SPLIT_LIKE:
            added.append(auto_action(gap))
        elif kind is GapClass.CRASH_LIKE:
            crashes += 1
        else:
            unclear.append(gap)
    merged = tuple(sorted((*accepted, *added), key=lambda a: a.ex_date))
    return merged, tuple(unclear), len(added), crashes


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
