"""When to buy after the signal (ADR 0011, steps S4-S5). Pure.

Minute bars are one day, oldest first, already on the daily data's (adjusted) price scale.
Each rule returns where the buy would have filled and the range seen from that bar on,
which is what a stop or goal can still hit that day. None = the rule never triggered.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import time
from decimal import Decimal

from swing_edge.domain.risk.money import to_rupees


@dataclass(frozen=True, slots=True)
class MinuteBar:
    at: time  # IST, start of the minute
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


@dataclass(frozen=True, slots=True)
class EntryFill:
    price: Decimal
    high: Decimal  # highest price from the fill bar to the close
    low: Decimal
    at: time | None = None


type BuyRule = Callable[[Sequence[MinuteBar]], EntryFill | None]

OPENING_RANGE_END = time(9, 30)  # first 15 minutes
VWAP_DEADLINE = time(10, 0)  # plan v3: "VWAP by 10:00"


def scale_to_daily(bars: Sequence[MinuteBar], daily_open: Decimal) -> list[MinuteBar]:
    """Put minute prices on the daily series' scale (splits/bonus adjustments)."""
    if not bars:
        return []
    factor = daily_open / bars[0].open
    return [
        replace(
            b,
            open=to_rupees(b.open * factor),
            high=to_rupees(b.high * factor),
            low=to_rupees(b.low * factor),
            close=to_rupees(b.close * factor),
        )
        for b in bars
    ]


def _fill(bars: Sequence[MinuteBar], index: int, price: Decimal) -> EntryFill:
    rest = bars[index:]
    return EntryFill(price, max(b.high for b in rest), min(b.low for b in rest), bars[index].at)


def at_time(start: time) -> BuyRule:
    """Buy at the open of the first minute at or after `start`."""

    def rule(bars: Sequence[MinuteBar]) -> EntryFill | None:
        for i, b in enumerate(bars):
            if b.at >= start:
                return _fill(bars, i, b.open)
        return None

    return rule


def range_breakout(bars: Sequence[MinuteBar]) -> EntryFill | None:
    """Buy when price breaks above the first 15 minutes' high; no break, no buy."""
    first = [b for b in bars if b.at < OPENING_RANGE_END]
    if not first:
        return None
    level = max(b.high for b in first)
    for i, b in enumerate(bars):
        if b.at >= OPENING_RANGE_END and b.high > level:
            return _fill(bars, i, max(level, b.open))
    return None


def vwap_dip(bars: Sequence[MinuteBar]) -> EntryFill | None:
    """From 9:30, buy on a dip to the day's VWAP so far; if none by 10:00, buy at 10:00."""
    value, volume = Decimal(0), 0
    for i, b in enumerate(bars):
        if b.at >= VWAP_DEADLINE:
            return _fill(bars, i, b.open)
        if b.at >= OPENING_RANGE_END and volume:
            vwap = to_rupees(value / volume)  # from earlier minutes only
            if b.low <= vwap:
                return _fill(bars, i, min(b.open, vwap))
        value += (b.high + b.low + b.close) / 3 * b.volume
        volume += b.volume
    return None


def live_breakout(
    bars: Sequence[MinuteBar], level: Decimal, needed_share: Decimal
) -> EntryFill | None:
    """Intraday breakout: a minute closes above `level` with enough volume so far.

    `needed_share` = volume needed as a share of this day's total (both on one scale).
    """
    total = sum(b.volume for b in bars)
    seen = 0
    for i, b in enumerate(bars):
        seen += b.volume
        if b.close > level and seen >= needed_share * total:
            after = bars[i + 1 :] or bars[i:]
            high, low = max(a.high for a in after), min(a.low for a in after)
            return EntryFill(b.close, max(high, b.close), min(low, b.close), b.at)
    return None


BUY_RULES: Mapping[str, BuyRule] = {
    "open 9:15": at_time(time(9, 15)),
    "9:30": at_time(time(9, 30)),
    "15-min breakout": range_breakout,
    "VWAP dip by 10:00": vwap_dip,
    "late 11:00": at_time(time(11, 0)),
    "late 13:00": at_time(time(13, 0)),
    "late 15:00": at_time(time(15, 0)),
}
