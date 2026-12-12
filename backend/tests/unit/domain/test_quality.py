from datetime import date

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot
from swing_edge.domain.signals.quality import (
    BanEntry,
    SurveillanceEntry,
    quality_reasons,
)
from swing_edge.domain.signals.quality import QualityReason as Q

D = date(2026, 12, 11)
GOOD = FundamentalsSnapshot(
    "ABC",
    D,
    "yfinance",
    roe_pct=18.0,
    debt_to_equity=0.4,
    sales_growth_pct=12.0,
    profit_growth_pct=15.0,
    sector="Industrials",
)


def check(symbol: str = "ABC", f: FundamentalsSnapshot | None = GOOD, **kw: object) -> list[Q]:
    args: dict[str, object] = {
        "universe": {"ABC"},
        "banned": set(),
        "surveillance": set(),
        "fundamentals": f,
        "check_fundamentals": True,
    }
    args.update(kw)
    return quality_reasons(symbol, **args)  # type: ignore[arg-type]


def test_passes() -> None:
    assert check() == []


def test_universe_ban_surveillance() -> None:
    assert check("XYZ", universe={"ABC"}) == [Q.NOT_IN_UNIVERSE]
    assert check(banned={"ABC"}) == [Q.FNO_BAN]
    assert check(surveillance={"ABC"}) == [Q.SURVEILLANCE]
    assert check(surveillance=None) == []  # unknown history: skipped, not guessed


def test_fundamental_rules() -> None:
    f = FundamentalsSnapshot(
        "ABC",
        D,
        "yfinance",
        roe_pct=12.0,
        debt_to_equity=1.0,
        sales_growth_pct=-1.0,
        profit_growth_pct=5.0,
        promoter_pledge_pct=10.0,
    )
    assert check(f=f) == [Q.WEAK_GROWTH, Q.HIGH_DEBT, Q.LOW_ROE, Q.HIGH_PLEDGE]


def test_missing_fundamentals() -> None:
    assert check(f=None) == [Q.NO_FUNDAMENTALS]
    no_roe = FundamentalsSnapshot("ABC", D, "yfinance", sales_growth_pct=1.0, profit_growth_pct=1.0)
    assert check(f=no_roe) == [Q.NO_FUNDAMENTALS]
    no_debt = FundamentalsSnapshot(
        "ABC", D, "yfinance", roe_pct=20.0, sales_growth_pct=1.0, profit_growth_pct=1.0
    )
    assert check(f=no_debt) == [Q.NO_FUNDAMENTALS]


def test_debt_exempt_sector_and_backtest_mode() -> None:
    bank = FundamentalsSnapshot(
        "ABC",
        D,
        "yfinance",
        roe_pct=15.0,
        debt_to_equity=8.0,
        sales_growth_pct=10.0,
        profit_growth_pct=10.0,
        sector="Financial Services",
    )
    assert check(f=bank) == []  # Financial Services exempt by default
    assert check(f=bank, debt_exempt_sectors=frozenset()) == [Q.HIGH_DEBT]
    assert check(f=None, check_fundamentals=False) == []


def test_entry_validation() -> None:
    with pytest.raises(InvalidModelError):
        BanEntry(D, "abc")
    with pytest.raises(InvalidModelError):
        SurveillanceEntry(D, "ABC", "")
