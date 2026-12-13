from datetime import date
from decimal import Decimal as D

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.journal.fills import Fill, average_slippage_bps, slippage_bps
from swing_edge.domain.portfolio.gate_c import gate_c_v2

DAY = date(2026, 12, 1)


def test_slippage_sign_by_side() -> None:
    buy = Fill(DAY, "ABC", "buy", 10, D("100.20"))
    sell = Fill(DAY, "ABC", "sell", 10, D("99.80"))
    assert slippage_bps(buy, D(100)) == pytest.approx(20.0)  # paid more: worse
    assert slippage_bps(sell, D(100)) == pytest.approx(20.0)  # got less: worse
    assert average_slippage_bps(
        [(buy, D(100)), (Fill(DAY, "X", "buy", 10, D(100)), D(100))]
    ) == pytest.approx(10.0, rel=1e-3)
    assert average_slippage_bps([]) is None


@pytest.mark.parametrize(
    ("side", "qty", "price"), [("hold", 1, D(1)), ("buy", 0, D(1)), ("sell", 1, D(0))]
)
def test_fill_validation(side: str, qty: int, price: D) -> None:
    with pytest.raises(InvalidModelError):
        Fill(DAY, "ABC", side, qty, price)


def test_gate_c_v2() -> None:
    ok = {c.name: c.passed for c in gate_c_v2(2.5, 0.051, 0.06, 12.0)}
    assert ok == {"months": True, "return_gap": True, "slippage_bps": True}
    bad = {c.name: c.passed for c in gate_c_v2(1.0, 0.0, 0.20, None)}
    assert bad == {"months": False, "return_gap": False, "slippage_bps": False}
    assert {c.name: c.passed for c in gate_c_v2(3, 0.015, 0.0, 5.0)}["return_gap"]  # 2-point floor
