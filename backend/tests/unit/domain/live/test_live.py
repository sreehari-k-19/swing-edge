from datetime import UTC, date, datetime
from decimal import Decimal as D
from zoneinfo import ZoneInfo

from swing_edge.domain.live.book import (
    LiveFill,
    cash,
    closed_trades,
    open_positions,
    stopped_recently,
)
from swing_edge.domain.live.rules import live_buy_ok, looks_closed, market_hours, stop_hit
from swing_edge.domain.portfolio.paper_trades import Side

IST = ZoneInfo("Asia/Kolkata")
IST_MON = datetime(2026, 12, 14, 10, 0, tzinfo=IST)  # a Monday, inside the session


def fill(side: Side, day: int, symbol: str = "A", price: str = "100", **kw: object) -> LiveFill:
    base = {
        "at": datetime(2026, 12, day, 5, 0, tzinfo=UTC),
        "lane": "L",
        "ref": date(2026, 12, 11),
        "symbol": symbol,
        "side": side,
        "quantity": 10,
        "price": D(price),
        "costs": D("5"),
        "reason": "card",
    }
    return LiveFill(**{**base, **kw})  # type: ignore[arg-type]  # test helper


def test_market_hours_weekday_session_only() -> None:
    assert market_hours(IST_MON)
    assert not market_hours(datetime(2026, 12, 14, 9, 14, tzinfo=IST))
    assert not market_hours(datetime(2026, 12, 14, 15, 31, tzinfo=IST))
    assert not market_hours(datetime(2026, 12, 12, 10, 0, tzinfo=IST))  # Saturday


def test_holiday_guard_needs_every_price_equal_to_the_last_close() -> None:
    last = {"A": D("100"), "B": D("50")}
    assert looks_closed({"A": D("100"), "B": D("50")}, last)
    assert not looks_closed({"A": D("100"), "B": D("51")}, last)
    assert not looks_closed({}, last)


def test_buy_gap_limit_and_stop() -> None:
    assert live_buy_ok(D("100"), D("105")) and not live_buy_ok(D("100"), D("105.05"))
    assert not live_buy_ok(D("100"), D("0"))
    assert stop_hit(D("90"), D("90")) and not stop_hit(D("90"), D("90.05"))
    assert not stop_hit(None, D("1"))


def test_book_cash_positions_and_closed_trade_after_costs() -> None:
    fills = [
        fill(Side.BUY, 14),
        fill(Side.SELL, 15, price="110", reason="stop"),
        fill(Side.BUY, 15, "B"),
    ]
    assert cash(fills, "L", D("10000")) == D("10000") - 1000 - 5 + 1100 - 5 - 1000 - 5
    assert set(open_positions(fills, "L")) == {"B"}
    (trade,) = closed_trades(fills, "L")
    assert trade.symbol == "A" and trade.reason == "stop"
    assert round(trade.pnl_pct, 4) == round((1100 - 5) / (1000 + 5) - 1, 4)
    assert trade.pnl == D("1100") - 5 - (D("1000") + 5)  # rupees, after both costs
    assert trade.entry_at == fills[0].at and trade.exit_at == fills[1].at  # real fill times
    assert open_positions(fills, "L")["B"].entry_at == fills[2].at
    assert cash(fills, "OTHER", D("10000")) == D("10000")  # lanes never mix


def test_cooldown_after_a_stop() -> None:
    fills = [fill(Side.BUY, 1), fill(Side.SELL, 2, reason="stop")]
    assert stopped_recently(fills, "L", "A", date(2026, 12, 20), 30)
    assert not stopped_recently(fills, "L", "A", date(2027, 1, 20), 30)
    assert not stopped_recently(fills, "L", "B", date(2026, 12, 20), 30)
