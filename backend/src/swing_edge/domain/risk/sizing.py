"""Stop, target, entry zone and position size (spec: risk engine). Pure, Decimal maths.

Rounding always favours safety: stops round down (risk is measured from the rounded stop),
targets and entry-zone tops round up, quantity rounds down.
"""

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.risk.money import floor_quantity
from swing_edge.domain.risk.settings import NSE_TICK, RiskSettings


def to_tick(price: Decimal, *, up: bool) -> Decimal:
    """Round to the NSE tick (0.05), up or down."""
    ticks = (price / NSE_TICK).to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR)
    return ticks * NSE_TICK


def entry_zone(close: Decimal, atr: Decimal, s: RiskSettings) -> tuple[Decimal, Decimal, Decimal]:
    """(entry_low, entry_high, skip_above) from the signal close and ATR."""
    if close <= 0 or atr <= 0:
        raise InvalidModelError("close and ATR must be positive")
    low = to_tick(close, up=False)
    high = max(to_tick(close + s.entry_zone_atr * atr, up=True), low)
    skip = max(to_tick(close + s.skip_above_atr * atr, up=True), high)
    return low, high, skip


def compute_stop(entry: Decimal, swing_low: Decimal, atr: Decimal, s: RiskSettings) -> Decimal:
    """Tighter (higher) of: one tick below the swing low, or entry - 1.5 ATR.

    Never wider than 8% below entry: a wider stop is clamped to 8%.
    """
    if entry <= 0 or atr <= 0:
        raise InvalidModelError("entry and ATR must be positive")
    atr_stop = entry - s.atr_stop_mult * atr
    candidates = [atr_stop, entry * (1 - s.max_stop_pct)]
    if s.use_swing_low:
        candidates.append(swing_low - s.swing_buffer)
    stop = max(candidates)
    stop = to_tick(stop, up=False)
    if stop >= entry or stop <= 0:
        raise InvalidModelError(f"no valid stop below entry {entry} (got {stop})")
    return stop


def compute_target(entry: Decimal, stop: Decimal, s: RiskSettings) -> Decimal:
    """Entry + reward_r x (entry - stop), rounded up so the target is at least 2R."""
    if stop >= entry:
        raise InvalidModelError("stop must be below entry")
    return to_tick(entry + s.reward_r * (entry - stop), up=True)


def position_size(
    entry: Decimal, stop: Decimal, risk_budget: Decimal, capital: Decimal, s: RiskSettings
) -> int:
    """Shares = risk budget / (entry - stop), floored, capped at 20% of capital per stock."""
    if stop >= entry:
        raise InvalidModelError("stop must be below entry")
    if risk_budget <= 0 or capital <= 0:
        return 0
    by_risk = floor_quantity(risk_budget / (entry - stop))
    by_capital = floor_quantity(capital * s.max_position_pct / entry)
    return min(by_risk, by_capital)


def time_stop_due(days_held: int, best_move_r: Decimal, s: RiskSettings) -> bool:
    """Exit if the trade has not moved 1R in our favour within the time-stop window."""
    return days_held >= s.time_stop_days and best_move_r < 1
