"""Portfolio-level rules: risk budget per trade and caps (spec: risk engine). Pure."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import Regime
from swing_edge.domain.risk.money import to_rupees
from swing_edge.domain.risk.settings import RiskSettings


class RejectReason(StrEnum):
    BEARISH_REGIME = "bearish_regime"
    DRAWDOWN_PAUSE = "drawdown_pause"
    WEEKLY_LOSS_LIMIT = "weekly_loss_limit"
    MAX_POSITIONS = "max_positions"
    SECTOR_CAP = "sector_cap"
    OPEN_RISK_CAP = "open_risk_cap"
    ALREADY_HOLDING = "already_holding"
    INVALID_LEVELS = "invalid_levels"
    ZERO_QUANTITY = "zero_quantity"
    COSTS_TOO_HIGH = "costs_too_high"


@dataclass(frozen=True, slots=True)
class OpenPosition:
    symbol: str
    sector: str | None
    open_risk: Decimal  # rupees still at risk to the current stop (0 once stop >= entry)


@dataclass(frozen=True, slots=True)
class PortfolioState:
    capital: Decimal  # current account value used for sizing
    peak_equity: Decimal  # highest account value so far
    week_pnl: Decimal  # realised + open P&L since Monday
    positions: tuple[OpenPosition, ...] = ()

    def __post_init__(self) -> None:
        if self.capital <= 0 or self.peak_equity < self.capital:
            raise InvalidModelError("need 0 < capital <= peak_equity")

    @property
    def drawdown(self) -> Decimal:
        return (self.peak_equity - self.capital) / self.peak_equity

    @property
    def open_risk(self) -> Decimal:
        return sum((p.open_risk for p in self.positions), Decimal(0))


def blocking_reasons(state: PortfolioState, regime: Regime, s: RiskSettings) -> list[RejectReason]:
    """Reasons no new trade may be opened at all today."""
    reasons = []
    if regime is Regime.BEARISH:
        reasons.append(RejectReason.BEARISH_REGIME)
    if state.drawdown >= s.drawdown_pause_pct:
        reasons.append(RejectReason.DRAWDOWN_PAUSE)
    if state.week_pnl <= -s.weekly_loss_limit_pct * state.capital:
        reasons.append(RejectReason.WEEKLY_LOSS_LIMIT)
    limit = s.neutral_max_positions if regime is Regime.NEUTRAL else s.max_positions
    if len(state.positions) >= limit:
        reasons.append(RejectReason.MAX_POSITIONS)
    return reasons


def risk_budget(state: PortfolioState, regime: Regime, s: RiskSettings) -> Decimal:
    """Rupees to risk on the next trade: 1% (0.5% neutral), halved in a 10% drawdown,
    never more than the remaining open-risk allowance, 0 if trading is blocked."""
    if blocking_reasons(state, regime, s):
        return Decimal(0)
    pct = s.neutral_risk_pct if regime is Regime.NEUTRAL else s.risk_pct
    if state.drawdown >= s.drawdown_halve_pct:
        pct /= 2
    remaining = s.max_open_risk_pct * state.capital - state.open_risk
    return to_rupees(max(Decimal(0), min(pct * state.capital, remaining)))


def candidate_reasons(
    symbol: str,
    sector: str | None,
    planned_risk: Decimal,
    *,
    state: PortfolioState,
    regime: Regime,
    s: RiskSettings,
) -> list[RejectReason]:
    """Portfolio reasons this particular candidate is rejected (empty = allowed)."""
    reasons = blocking_reasons(state, regime, s)
    if any(p.symbol == symbol for p in state.positions):
        reasons.append(RejectReason.ALREADY_HOLDING)
    if sector is not None and _sector_count(state.positions, sector) >= s.max_per_sector:
        reasons.append(RejectReason.SECTOR_CAP)
    if state.open_risk + planned_risk > s.max_open_risk_pct * state.capital:
        reasons.append(RejectReason.OPEN_RISK_CAP)
    return reasons


def _sector_count(positions: Sequence[OpenPosition], sector: str) -> int:
    return sum(p.sector == sector for p in positions)
