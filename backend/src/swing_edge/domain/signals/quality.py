"""Gate 2: liquidity and quality filter (spec: strategy engine, Gate 2). Pure.

Liquidity (turnover >= Rs 20 cr, price >= Rs 50) is the point-in-time universe.
Fundamentals have no history (ADR 0003): the backtest runs with
`check_fundamentals=False`; live runs use the latest known snapshot.
"""

from collections.abc import Set
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot
from swing_edge.domain.market.models import validate_ticker

MIN_ROE_PCT = 12.0  # spec: ROE above 12%
MAX_DEBT_TO_EQUITY = 1.0  # spec: debt to equity under 1
MAX_PLEDGE_PCT = 10.0  # spec: promoter pledge under 10%
# Banks and NBFCs borrow by design, so D/E < 1 would exclude every one of them
# (user decision 2026-12-12). Matches yfinance's sector name.
DEBT_EXEMPT_SECTORS = frozenset({"Financial Services"})


class QualityReason(StrEnum):
    NOT_IN_UNIVERSE = "not_in_universe"
    FNO_BAN = "fno_ban"
    SURVEILLANCE = "surveillance"
    NO_FUNDAMENTALS = "no_fundamentals"
    WEAK_GROWTH = "weak_growth"
    HIGH_DEBT = "high_debt"
    LOW_ROE = "low_roe"
    HIGH_PLEDGE = "high_pledge"


@dataclass(frozen=True, slots=True)
class BanEntry:
    """A stock in the F&O ban period on `trade_date`."""

    trade_date: date
    symbol: str

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)


@dataclass(frozen=True, slots=True)
class SurveillanceEntry:
    """A stock under ASM/GSM surveillance as seen on `as_of`."""

    as_of: date
    symbol: str
    measure: str  # e.g. "LTASM Stage I", "GSM Stage LXII"

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if not self.measure:
            raise InvalidModelError(f"{self.symbol}: empty surveillance measure")


def quality_reasons(
    symbol: str,
    *,
    universe: Set[str],
    banned: Set[str],
    surveillance: Set[str] | None,
    fundamentals: FundamentalsSnapshot | None,
    check_fundamentals: bool,
    debt_exempt_sectors: Set[str] = DEBT_EXEMPT_SECTORS,
) -> list[QualityReason]:
    """Reasons `symbol` fails Gate 2 (empty = passes).

    `surveillance=None` means the list is unknown for that day (history does not exist):
    the check is skipped, never guessed. Promoter pledge is checked only when known.
    """
    reasons = []
    if symbol not in universe:
        reasons.append(QualityReason.NOT_IN_UNIVERSE)
    if symbol in banned:
        reasons.append(QualityReason.FNO_BAN)
    if surveillance is not None and symbol in surveillance:
        reasons.append(QualityReason.SURVEILLANCE)
    if check_fundamentals:
        reasons += _fundamental_reasons(fundamentals, debt_exempt_sectors)
    return reasons


def _fundamental_reasons(
    f: FundamentalsSnapshot | None, debt_exempt_sectors: Set[str]
) -> list[QualityReason]:
    if f is None or None in (f.sales_growth_pct, f.profit_growth_pct, f.roe_pct):
        return [QualityReason.NO_FUNDAMENTALS]
    reasons = []
    if (f.sales_growth_pct or 0) <= 0 or (f.profit_growth_pct or 0) <= 0:
        reasons.append(QualityReason.WEAK_GROWTH)
    if f.sector not in debt_exempt_sectors:
        if f.debt_to_equity is None:
            reasons.append(QualityReason.NO_FUNDAMENTALS)
        elif f.debt_to_equity >= MAX_DEBT_TO_EQUITY:
            reasons.append(QualityReason.HIGH_DEBT)
    if (f.roe_pct or 0) <= MIN_ROE_PCT:
        reasons.append(QualityReason.LOW_ROE)
    if f.promoter_pledge_pct is not None and f.promoter_pledge_pct >= MAX_PLEDGE_PCT:
        reasons.append(QualityReason.HIGH_PLEDGE)
    return reasons
