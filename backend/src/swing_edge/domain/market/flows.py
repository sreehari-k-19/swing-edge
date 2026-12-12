"""Institutional flows: FII/DII daily totals and bulk/block deals (ADR 0003). Pure models.

Both are collected daily from now on (no free history); they are not used in backtests.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import validate_ticker


class FlowCategory(StrEnum):
    FII = "FII"
    DII = "DII"


@dataclass(frozen=True, slots=True)
class FiiDiiFlow:
    """Cash-market totals for one day, in Rs crore."""

    trade_date: date
    category: FlowCategory
    buy_value: float
    sell_value: float
    net_value: float

    def __post_init__(self) -> None:
        if self.buy_value < 0 or self.sell_value < 0:
            raise InvalidModelError(f"{self.trade_date} {self.category}: negative flow")


class DealKind(StrEnum):
    BULK = "bulk"
    BLOCK = "block"


class DealSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True, slots=True)
class Deal:
    trade_date: date
    symbol: str
    kind: DealKind
    client: str
    side: DealSide
    quantity: int
    price: float

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if self.quantity <= 0 or self.price <= 0:
            raise InvalidModelError(f"{self.symbol} {self.trade_date}: bad deal size or price")
