from datetime import date
from decimal import Decimal as D

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.journal.fills import Fill, average_slippage_bps, slippage_bps
from swing_edge.domain.portfolio.gate_c import GateCCheck, gate_c_v2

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


def _names(checks: list[GateCCheck]) -> dict[str, bool]:
    return {c.name: c.passed for c in checks}


def test_gate_c_v2() -> None:
    ok = _names(gate_c_v2(2.5, 0.051, 0.06, 12.0, 0.97, 0.08))
    assert all(ok.values())
    assert set(ok) == {"months", "return_gap", "drawdown", "slippage_bps", "rule_following"}
    bad = _names(gate_c_v2(1.0, 0.0, 0.20, None, None, 0.25))
    assert not any(bad.values())


def test_gate_c_v2_user_numbers() -> None:
    def run(**kw: float | None) -> dict[str, bool]:
        base = {"paper": 0.05, "bt": 0.06, "slip": 10.0, "rules": 0.96, "dd": 0.05}
        base.update(kw)
        return _names(
            gate_c_v2(3, base["paper"], base["bt"], base["slip"], base["rules"], base["dd"])
        )  # type: ignore[arg-type]

    assert run(paper=0.0, bt=0.0201)["return_gap"] is False  # just over 2 points
    assert run(paper=0.0, bt=0.0199)["return_gap"] is True
    assert run(slip=15.0)["slippage_bps"] and not run(slip=15.1)["slippage_bps"]
    assert run(rules=0.95)["rule_following"] and not run(rules=0.94)["rule_following"]
    assert run(dd=0.19)["drawdown"] and not run(dd=0.20)["drawdown"]
