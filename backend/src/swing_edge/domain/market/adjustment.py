"""Split and bonus adjustment (spec: data validation rules; ADR 0003). Pure functions.

`ratio` is shares after / shares before: 2.0 for a 1:1 bonus or a 2-for-1 split.
A raw price before the ex-date times `factor` gives the price in today's share terms.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from itertools import pairwise

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import Candle, validate_ticker

# spec: moves over 20% must be checked against corporate actions. 1 / 1.25 = a 20% drop.
MIN_SUSPECT_RATIO = 1.25
# Ratios that real NSE splits and bonuses produce (bonus a:b gives (a+b)/b).
COMMON_RATIOS = (1.25, 4 / 3, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 10.0)
RATIO_TOLERANCE = 0.06
# A source's ex-date may differ from the price gap by a day or two.
MATCH_WINDOW = timedelta(days=3)
# Priority when two sources give an action for the same day: lower wins.
SOURCE_PRIORITY = {"manual": 0, "nse": 1, "yfinance": 2}


class ActionKind(StrEnum):
    SPLIT = "split"
    BONUS = "bonus"


@dataclass(frozen=True, slots=True)
class CorporateAction:
    symbol: str
    ex_date: date
    kind: ActionKind
    ratio: float
    source: str

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if not self.ratio > 0 or self.ratio == 1:
            raise InvalidModelError(f"{self.symbol} {self.ex_date}: bad ratio {self.ratio}")


@dataclass(frozen=True, slots=True)
class GapSuspect:
    """An overnight drop big enough to be a split or bonus."""

    symbol: str
    ex_date: date
    prev_close: float
    open: float
    implied_ratio: float
    matched_ratio: float | None


@dataclass(frozen=True, slots=True)
class FactorSegment:
    """Rows with start <= trade_date < end get `factor`. `start=None` means from the beginning."""

    start: date | None
    end: date
    factor: float


@dataclass(frozen=True, slots=True)
class Reconciliation:
    accepted: tuple[CorporateAction, ...]
    unexplained: tuple[GapSuspect, ...]


def match_ratio(implied: float) -> float | None:
    """Nearest common split/bonus ratio within tolerance, else None."""
    best = min(COMMON_RATIOS, key=lambda r: abs(implied / r - 1))
    return best if abs(implied / best - 1) <= RATIO_TOLERANCE else None


def find_split_gaps(candles: Sequence[Candle]) -> list[GapSuspect]:
    """Gaps where prev close / open >= 1.25. `candles`: one symbol, oldest first, raw prices."""
    suspects = []
    for prev, cur in pairwise(candles):
        implied = prev.close / cur.open
        if implied >= MIN_SUSPECT_RATIO:
            suspects.append(
                GapSuspect(
                    cur.symbol, cur.trade_date, prev.close, cur.open, implied, match_ratio(implied)
                )
            )
    return suspects


def reconcile(
    actions: Iterable[CorporateAction], suspects: Iterable[GapSuspect], as_of: date
) -> Reconciliation:
    """Keep one action per (symbol, ex_date) by source priority; list gaps no action explains.

    Actions with an ex-date after `as_of` (announced, not yet effective) are ignored:
    applying them early would wrongly scale every existing price.
    """
    best: dict[tuple[str, date], CorporateAction] = {}
    for action in actions:
        if action.ex_date > as_of:
            continue
        key = (action.symbol, action.ex_date)
        current = best.get(key)
        if current is None or _priority(action) < _priority(current):
            best[key] = action
    accepted = tuple(sorted(best.values(), key=lambda a: (a.symbol, a.ex_date)))
    unexplained = tuple(s for s in suspects if not explaining(accepted, [s]))
    return Reconciliation(accepted, unexplained)


def explaining(
    actions: Iterable[CorporateAction], suspects: Sequence[GapSuspect]
) -> list[CorporateAction]:
    """Actions within the match window of at least one suspect gap of the same symbol."""
    return [
        a
        for a in actions
        if any(
            a.symbol == s.symbol and abs(a.ex_date - s.ex_date) <= MATCH_WINDOW for s in suspects
        )
    ]


def adjustment_segments(actions: Iterable[CorporateAction]) -> list[FactorSegment]:
    """Date ranges with a constant factor, newest first. On/after the last ex-date: 1.0."""
    segments = []
    factor = 1.0
    ordered = sorted(actions, key=lambda a: a.ex_date, reverse=True)
    for i, action in enumerate(ordered):
        factor /= action.ratio
        start = ordered[i + 1].ex_date if i + 1 < len(ordered) else None
        segments.append(FactorSegment(start, action.ex_date, factor))
    return segments


def adjustment_factors(dates: Sequence[date], actions: Iterable[CorporateAction]) -> list[float]:
    """Factor for each date, from the same segments the database uses."""
    segments = adjustment_segments(actions)
    return [_factor_on(day, segments) for day in dates]


def _factor_on(day: date, segments: Sequence[FactorSegment]) -> float:
    for seg in segments:
        if day < seg.end and (seg.start is None or day >= seg.start):
            return seg.factor
    return 1.0


def _priority(action: CorporateAction) -> int:
    return SOURCE_PRIORITY.get(action.source, len(SOURCE_PRIORITY))
