"""Live paper watch rules (ADR 0015). Pure: callers pass the clock and the prices in."""

from collections.abc import Mapping
from datetime import datetime, time
from decimal import Decimal

from swing_edge.domain.alerts.rules import GAP_LIMIT

MARKET_OPEN, MARKET_CLOSE = time(9, 15), time(15, 30)  # NSE cash session, IST
LIVE_CAPITAL = Decimal("100000")  # every paper lane starts with Rs 1 lakh
V2_LANE, SWING_LANE = "live_v2", "live_ai_swing"
MAX_OPEN_SWING = 5  # ADR 0014 / 0015
COOLDOWN_DAYS = 30  # no re-buy this long after a stop-out
MIN_POLL_SECONDS = 5
SATURDAY = 5  # weekday() of the first weekend day


def market_hours(now_ist: datetime) -> bool:
    """Weekday and inside the cash session. Holidays are caught by `looks_closed`."""
    return now_ist.weekday() < SATURDAY and MARKET_OPEN <= now_ist.time() <= MARKET_CLOSE


def looks_closed(prices: Mapping[str, Decimal], last_closes: Mapping[str, Decimal]) -> bool:
    """True when no watched price differs from its last close (exchange holiday or dead feed)."""
    pairs = [(p, last_closes[s]) for s, p in prices.items() if s in last_closes]
    return bool(pairs) and all(p == c for p, c in pairs)


def live_buy_ok(ref_price: Decimal, live: Decimal) -> bool:
    """A card buy may fill unless the price is already over the 5% gap limit (ADR 0010)."""
    return live > 0 and live <= ref_price * (1 + GAP_LIMIT)


def stop_hit(stop_price: Decimal | None, live: Decimal) -> bool:
    return stop_price is not None and live > 0 and live <= stop_price


def target_hit(target_price: Decimal | None, live: Decimal) -> bool:
    """The live price has reached the profit target (ADR 0016)."""
    return target_price is not None and live > 0 and live >= target_price
