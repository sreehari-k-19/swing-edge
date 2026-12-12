"""Journal trade: what was planned and what actually happened (spec: journal)."""

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import validate_ticker
from swing_edge.domain.risk.money import to_rupees
from swing_edge.domain.signals.models import SetupType

R_PLACES = Decimal("0.01")


class ExitReason(StrEnum):
    TARGET = "target"
    STOP = "stop"
    TIME_STOP = "time_stop"
    TRAIL_STOP = "trail_stop"  # rest of a position closed by its trailing stop
    MANUAL = "manual"


class MistakeTag(StrEnum):
    """One-tap tags for discipline review."""

    CHASED_ENTRY = "chased_entry"
    MOVED_STOP = "moved_stop"
    EXITED_EARLY = "exited_early"
    IGNORED_STOP = "ignored_stop"
    OVERSIZED = "oversized"


@dataclass(frozen=True, slots=True)
class Trade:
    """A long trade. Open while `exit_*` fields are None; `costs` are all charges paid so far."""

    symbol: str
    setup: SetupType
    entry_date: date
    entry_price: Decimal
    quantity: int
    stop_loss: Decimal
    target: Decimal
    exit_date: date | None = None
    exit_price: Decimal | None = None
    exit_reason: ExitReason | None = None
    costs: Decimal = Decimal(0)
    tags: tuple[MistakeTag, ...] = ()

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if self.quantity < 1:
            raise InvalidModelError(f"{self.symbol}: quantity must be at least 1")
        if not 0 < self.stop_loss < self.entry_price < self.target:
            raise InvalidModelError(f"{self.symbol}: need 0 < stop < entry < target")
        if self.costs < 0:
            raise InvalidModelError(f"{self.symbol}: costs cannot be negative")
        self._check_exit()

    def _check_exit(self) -> None:
        exit_fields = (self.exit_date, self.exit_price, self.exit_reason)
        if any(f is None for f in exit_fields) and any(f is not None for f in exit_fields):
            raise InvalidModelError(f"{self.symbol}: exit date, price and reason go together")
        if self.exit_date is not None and self.exit_date < self.entry_date:
            raise InvalidModelError(f"{self.symbol}: exit before entry")
        if self.exit_price is not None and self.exit_price <= 0:
            raise InvalidModelError(f"{self.symbol}: exit price must be > 0")

    @property
    def is_open(self) -> bool:
        return self.exit_date is None

    @property
    def initial_risk(self) -> Decimal:
        """1R in rupees: what was at risk between entry and the original stop."""
        return to_rupees((self.entry_price - self.stop_loss) * self.quantity)

    @property
    def net_pnl(self) -> Decimal | None:
        """Rupee result after costs; None while open."""
        if self.exit_price is None:
            return None
        return to_rupees((self.exit_price - self.entry_price) * self.quantity - self.costs)

    @property
    def r_multiple(self) -> Decimal | None:
        """Net result in R; None while open."""
        pnl = self.net_pnl
        if pnl is None:
            return None
        return (pnl / self.initial_risk).quantize(R_PLACES)

    def close(
        self, exit_date: date, exit_price: Decimal, reason: ExitReason, exit_costs: Decimal
    ) -> "Trade":
        """Return a closed copy; the original stays unchanged."""
        if not self.is_open:
            raise InvalidModelError(f"{self.symbol}: trade already closed")
        return replace(
            self,
            exit_date=exit_date,
            exit_price=exit_price,
            exit_reason=reason,
            costs=self.costs + exit_costs,
        )
