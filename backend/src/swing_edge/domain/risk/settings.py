"""Risk engine settings. Defaults are the spec values (spec: risk engine and trade output).

Details the spec leaves open are marked ASSUMPTION; all four were confirmed by the user
on 2026-12-12. Change them only with the user's approval.
"""

from dataclasses import dataclass
from decimal import Decimal

from swing_edge.core.errors import InvalidModelError

NSE_TICK = Decimal("0.05")


@dataclass(frozen=True, slots=True)
class RiskSettings:
    # Per-trade rules:
    risk_pct: Decimal = Decimal("0.01")  # spec: 1% of capital
    neutral_risk_pct: Decimal = Decimal("0.005")  # spec: 0.5% in neutral regime
    atr_stop_mult: Decimal = Decimal("1.5")  # spec: entry - 1.5 x ATR(14)
    max_stop_pct: Decimal = Decimal("0.08")  # spec: stop never wider than 8%
    reward_r: Decimal = Decimal(2)  # spec: first target 2R
    max_position_pct: Decimal = Decimal("0.20")  # spec: cap 20% of capital per stock
    time_stop_days: int = 7  # spec: exit if no 1R move within 7 trading days
    # Cost filter, from the spec:
    max_cost_pct_of_value: Decimal = Decimal("0.003")  # skip if round trip > 0.3% of value
    max_cost_share_of_risk: Decimal = Decimal("0.15")  # ... or > 15% of planned risk
    # Portfolio caps, all from the spec:
    max_open_risk_pct: Decimal = Decimal("0.05")  # 5% of capital across open trades
    max_positions: int = 5
    neutral_max_positions: int = 3  # spec: neutral regime, max 3 open trades
    max_per_sector: int = 2
    weekly_loss_limit_pct: Decimal = Decimal("0.03")  # stop new trades after 3% weekly loss
    drawdown_halve_pct: Decimal = Decimal("0.10")  # halve size at 10% drawdown
    drawdown_pause_pct: Decimal = Decimal("0.15")  # pause at 15% drawdown
    # ASSUMPTION: "below recent swing low" = one NSE tick below it.
    swing_buffer: Decimal = NSE_TICK
    # Research switch (exit/stop study): False = stop from ATR only, ignoring the swing low.
    use_swing_low: bool = True
    # ASSUMPTION: entry zone = [signal close, close + 0.25 ATR]; skip above close + 0.5 ATR.
    entry_zone_atr: Decimal = Decimal("0.25")
    skip_above_atr: Decimal = Decimal("0.5")
    # ASSUMPTION: "never wider than 8%" clamps the stop to 8% (risk stays 1% via sizing).
    # ASSUMPTION: the cost filter counts charges only, not slippage (see CostBreakdown.charges).

    def __post_init__(self) -> None:
        if not 0 < self.neutral_risk_pct <= self.risk_pct <= Decimal("0.02"):
            raise InvalidModelError("risk percentages must satisfy 0 < neutral <= base <= 2%")
        if not 0 < self.max_stop_pct < 1 or self.reward_r < 1:
            raise InvalidModelError("bad stop or reward settings")
        if not 0 < self.drawdown_halve_pct < self.drawdown_pause_pct < 1:
            raise InvalidModelError("drawdown brake levels must satisfy 0 < halve < pause < 1")
        if self.skip_above_atr < self.entry_zone_atr:
            raise InvalidModelError("skip level must be at or above the entry zone")
