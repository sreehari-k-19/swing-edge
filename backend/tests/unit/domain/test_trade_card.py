from datetime import date
from decimal import Decimal

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.risk.models import TradeCard
from swing_edge.domain.signals.models import SetupType


def card(**overrides: object) -> TradeCard:
    # Spec example: entry 502-506, skip above 510, stop 482, target 542, 50 shares
    fields: dict[str, object] = {
        "symbol": "ABC",
        "setup": SetupType.TREND_PULLBACK,
        "as_of": date(2026, 12, 11),
        "score": 78.0,
        "entry_low": Decimal(502),
        "entry_high": Decimal(506),
        "skip_above": Decimal(510),
        "stop_loss": Decimal(482),
        "target": Decimal(542),
        "quantity": 50,
        "expected_hold_days": (5, 10),
    }
    fields.update(overrides)
    return TradeCard(**fields)  # type: ignore[arg-type]


def test_risk_maths_from_worst_fill() -> None:
    c = card()
    assert c.risk_per_share == Decimal(24)
    assert c.risk_amount == Decimal("1200.00")
    assert c.position_value == Decimal("25300.00")
    assert c.reward_to_risk == Decimal("1.50")


@pytest.mark.parametrize(
    "overrides",
    [
        {"stop_loss": Decimal(502)},  # stop not below entry
        {"entry_low": Decimal(507)},  # low above high
        {"skip_above": Decimal(505)},  # skip inside zone
        {"target": Decimal(506)},  # target not above zone
        {"quantity": 0},
        {"expected_hold_days": (0, 5)},
        {"expected_hold_days": (10, 5)},
        {"score": 101.0},
        {"stop_loss": Decimal(0)},
    ],
)
def test_invalid_card(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidModelError):
        card(**overrides)
