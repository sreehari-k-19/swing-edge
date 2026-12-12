from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.journal.models import ExitReason, MistakeTag, Trade
from swing_edge.domain.signals.models import SetupType

ENTRY = date(2026, 12, 1)


def trade(**overrides: object) -> Trade:
    fields: dict[str, object] = {
        "symbol": "ABC",
        "setup": SetupType.TREND_PULLBACK,
        "entry_date": ENTRY,
        "entry_price": Decimal(500),
        "quantity": 50,
        "stop_loss": Decimal(480),
        "target": Decimal(540),
    }
    fields.update(overrides)
    return Trade(**fields)  # type: ignore[arg-type]


def test_open_trade() -> None:
    t = trade()
    assert t.is_open
    assert t.initial_risk == Decimal("1000.00")
    assert t.net_pnl is None
    assert t.r_multiple is None


def test_close_at_target_is_2r_minus_costs() -> None:
    t = trade(costs=Decimal(20)).close(
        date(2026, 12, 8), Decimal(540), ExitReason.TARGET, Decimal(30)
    )
    assert not t.is_open
    assert t.costs == Decimal(50)
    assert t.net_pnl == Decimal("1950.00")
    assert t.r_multiple == Decimal("1.95")


def test_close_returns_copy() -> None:
    t = trade()
    t.close(date(2026, 12, 2), Decimal(480), ExitReason.STOP, Decimal(0))
    assert t.is_open


def test_cannot_close_twice() -> None:
    closed = trade().close(date(2026, 12, 2), Decimal(480), ExitReason.STOP, Decimal(0))
    with pytest.raises(InvalidModelError):
        closed.close(date(2026, 12, 3), Decimal(490), ExitReason.MANUAL, Decimal(0))


@pytest.mark.parametrize(
    "overrides",
    [
        {"quantity": 0},
        {"stop_loss": Decimal(500)},
        {"target": Decimal(500)},
        {"costs": Decimal(-1)},
        {"exit_date": date(2026, 12, 5)},  # partial exit fields
        {
            "exit_date": date(2026, 11, 30),
            "exit_price": Decimal(510),
            "exit_reason": ExitReason.MANUAL,
        },
        {"exit_date": ENTRY, "exit_price": Decimal(0), "exit_reason": ExitReason.STOP},
    ],
)
def test_invalid_trade(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidModelError):
        trade(**overrides)


def test_tags_kept() -> None:
    assert trade(tags=(MistakeTag.CHASED_ENTRY,)).tags == (MistakeTag.CHASED_ENTRY,)


@given(
    entry=st.decimals(min_value=10, max_value=10_000, places=2),
    stop_pct=st.decimals(min_value="0.01", max_value="0.08", places=3),
    qty=st.integers(min_value=1, max_value=10_000),
)
def test_stop_out_without_costs_is_minus_one_r(entry: Decimal, stop_pct: Decimal, qty: int) -> None:
    stop = (entry * (1 - stop_pct)).quantize(Decimal("0.05"))
    t = trade(entry_price=entry, stop_loss=stop, target=entry * 2, quantity=qty)
    closed = t.close(ENTRY, stop, ExitReason.STOP, Decimal(0))
    assert closed.r_multiple == Decimal("-1.00")
