"""Journal fills and slippage against the card (spec: journal; Gate C). Pure."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import validate_ticker

BUY, SELL = "buy", "sell"


@dataclass(frozen=True, slots=True)
class Fill:
    fill_date: date
    symbol: str
    side: str
    quantity: int
    price: Decimal
    card_date: date | None = None
    note: str = ""

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if self.side not in (BUY, SELL):
            raise InvalidModelError(f"side must be buy or sell, got {self.side!r}")
        if self.quantity < 1 or self.price <= 0:
            raise InvalidModelError(f"{self.symbol}: quantity and price must be positive")


def slippage_bps(fill: Fill, reference: Decimal) -> float:
    """Cost of the fill vs the reference price, in basis points (positive = worse)."""
    diff = fill.price - reference if fill.side == BUY else reference - fill.price
    return float(diff / reference * 10_000)


def average_slippage_bps(pairs: Iterable[tuple[Fill, Decimal]]) -> float | None:
    """Value-weighted average slippage; None if there are no fills."""
    total = weight = Decimal(0)
    for fill, ref in pairs:
        value = fill.price * fill.quantity
        total += Decimal(str(slippage_bps(fill, ref))) * value
        weight += value
    return float(total / weight) if weight else None
