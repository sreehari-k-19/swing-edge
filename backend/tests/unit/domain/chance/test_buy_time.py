"""v3 buy-time rules on one day of minute bars (ADR 0011)."""

from datetime import time
from decimal import Decimal

from swing_edge.domain.chance.buy_time import (
    BUY_RULES,
    MinuteBar,
    live_breakout,
    scale_to_daily,
)

D = Decimal


def bar(at: str, *ohlc: str, volume: int = 100) -> MinuteBar:
    o, h, low, c = (D(v) for v in ohlc)
    return MinuteBar(time.fromisoformat(at), o, h, low, c, volume)


DAY = [
    bar("09:15", "100", "102", "99", "101"),
    bar("09:29", "101", "103", "100", "102"),
    bar("09:30", "102", "102", "101", "101"),
    bar("09:45", "102", "105", "102", "104"),
    bar("10:00", "104", "106", "103", "105"),
    bar("15:00", "105", "107", "104", "106"),
]


def test_time_rules_use_that_minute_and_the_range_after_it() -> None:
    fill = BUY_RULES["9:30"](DAY)
    assert fill is not None
    assert (fill.price, fill.high, fill.low) == (D(102), D(107), D(101))
    late = BUY_RULES["late 15:00"](DAY)
    assert late is not None and late.price == D(105)


def test_range_breakout_buys_at_the_level_or_not_at_all() -> None:
    fill = BUY_RULES["15-min breakout"](DAY)
    assert fill is not None and (fill.price, fill.at) == (D(103), time(9, 45))
    assert BUY_RULES["15-min breakout"](DAY[:3]) is None


def test_vwap_dip() -> None:
    fill = BUY_RULES["VWAP dip by 10:00"](DAY)
    assert fill is not None and fill.at == time(9, 30)
    assert fill.price <= D(102)


def test_live_breakout_needs_level_and_volume() -> None:
    fill = live_breakout(DAY, D(103), D("0.5"))
    assert fill is not None and (fill.price, fill.at) == (D(104), time(9, 45))
    assert live_breakout(DAY, D(200), D("0.5")) is None


def test_scale_to_daily() -> None:
    scaled = scale_to_daily(DAY, D(50))
    assert (scaled[0].open, scaled[0].high) == (D("50.00"), D("51.00"))
    assert scale_to_daily([], D(50)) == []
