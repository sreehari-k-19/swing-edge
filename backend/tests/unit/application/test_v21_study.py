"""v2.1 study rules (docs/v2.1-test-plan.md): the go/no-go is mechanical."""

from swing_edge.application.backtest.v21_study import Numbers, go_no_go

V1 = Numbers(0.27, 0.94, 0.31, 0.15, 0.48)
BENCH = Numbers(0.15, 0.50, 0.38, 0.098, 0.26)


def _go(v21: Numbers, bench: Numbers = BENCH) -> bool:
    return all(ok for _, ok in go_no_go(V1, v21, {"B": (v21, bench)}))


def test_passes_when_all_three_rules_hold() -> None:
    assert _go(Numbers(0.26, 0.90, 0.30, 0.11, 0.30))  # Sharpe 0.04 below v1 is allowed


def test_each_rule_can_fail() -> None:
    assert not _go(Numbers(0.26, 0.88, 0.20, 0.11, 0.30))  # Sharpe more than 0.05 below
    assert not _go(Numbers(0.26, 1.00, 0.32, 0.11, 0.30))  # worse drawdown
    assert not _go(Numbers(0.26, 1.00, 0.20, 0.09, 0.30))  # loses without 2021 and 2023
    assert not _go(Numbers(0.26, 1.00, 0.20, 0.11, 0.25))  # return ok, Sharpe not
