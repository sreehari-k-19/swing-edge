"""Trade card: the final, risk-checked plan for one pick (spec: daily trade card)."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import validate_ticker
from swing_edge.domain.risk.money import to_rupees
from swing_edge.domain.signals.models import MAX_SCORE, MIN_SCORE, SetupType


@dataclass(frozen=True, slots=True)
class TradeCard:
    """Long-only plan. Risk is measured from the top of the entry zone (worst fill)."""

    symbol: str
    setup: SetupType
    as_of: date
    score: float
    entry_low: Decimal
    entry_high: Decimal
    skip_above: Decimal
    stop_loss: Decimal
    target: Decimal
    quantity: int
    expected_hold_days: tuple[int, int]
    reason: str = ""
    risks: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if not MIN_SCORE <= self.score <= MAX_SCORE:
            raise InvalidModelError(f"{self.symbol}: score {self.score} outside 0-100")
        if not 0 < self.stop_loss < self.entry_low <= self.entry_high <= self.skip_above:
            raise InvalidModelError(
                f"{self.symbol}: need 0 < stop < entry_low <= entry_high <= skip_above"
            )
        if self.target <= self.entry_high:
            raise InvalidModelError(f"{self.symbol}: target must be above the entry zone")
        if self.quantity < 1:
            raise InvalidModelError(f"{self.symbol}: quantity must be at least 1")
        low_days, high_days = self.expected_hold_days
        if not 1 <= low_days <= high_days:
            raise InvalidModelError(f"{self.symbol}: bad hold window {self.expected_hold_days}")

    @property
    def risk_per_share(self) -> Decimal:
        return self.entry_high - self.stop_loss

    @property
    def risk_amount(self) -> Decimal:
        """Rupees lost if filled at the top of the zone and stopped out (before costs)."""
        return to_rupees(self.risk_per_share * self.quantity)

    @property
    def position_value(self) -> Decimal:
        return to_rupees(self.entry_high * self.quantity)

    @property
    def reward_to_risk(self) -> Decimal:
        """Target distance in R from the worst fill."""
        return ((self.target - self.entry_high) / self.risk_per_share).quantize(Decimal("0.01"))
