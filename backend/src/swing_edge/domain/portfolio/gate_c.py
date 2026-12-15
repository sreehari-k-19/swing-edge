"""Gate C for v2 (paper trading vs shadow backtest). Pure.

Pass numbers set by the user 2026-12-15 (docs/v2.1-test-plan.md): paper within 2 points of
the shadow simulation on the same dates, real slippage <= 15 bps per side, >= 95% of card
lines followed, and a 20% drawdown means stop and review. Twelve months cannot confirm an edge.
"""

from dataclasses import dataclass

MIN_MONTHS = 2  # spec: 2-3 months of paper trading
MAX_RETURN_GAP = 0.02  # user 2026-12-15: within about 2 points of the shadow simulation
MAX_SLIPPAGE_BPS = 15.0  # user 2026-12-15: 0.15% per side
MIN_RULE_FOLLOWING = 0.95  # user 2026-12-15: 95% of trades follow the rules
STOP_DRAWDOWN = 0.20  # user 2026-12-15: at 20% stop and review


@dataclass(frozen=True, slots=True)
class GateCCheck:
    name: str
    value: float
    required: str
    passed: bool


def gate_c_v2(  # noqa: PLR0917 - one value per pass criterion
    months: float,
    paper_return: float,
    backtest_return: float,
    slippage_bps: float | None,
    rule_following: float | None = None,
    drawdown: float = 0.0,
) -> list[GateCCheck]:
    """Paper-trading pass checks; missing real-fill data fails its check."""
    gap = abs(paper_return - backtest_return)
    checks = [
        GateCCheck("months", months, f">= {MIN_MONTHS}", months >= MIN_MONTHS),
        GateCCheck("return_gap", gap, f"<= {MAX_RETURN_GAP:.0%}", gap <= MAX_RETURN_GAP),
        GateCCheck("drawdown", drawdown, f"< {STOP_DRAWDOWN:.0%}", drawdown < STOP_DRAWDOWN),
    ]
    if slippage_bps is None:
        checks.append(GateCCheck("slippage_bps", 0.0, "real fills logged", False))
    else:
        checks.append(
            GateCCheck("slippage_bps", slippage_bps, f"<= {MAX_SLIPPAGE_BPS:.0f}",
                       slippage_bps <= MAX_SLIPPAGE_BPS)
        )  # fmt: skip
    if rule_following is None:
        checks.append(GateCCheck("rule_following", 0.0, "real fills logged", False))
    else:
        checks.append(
            GateCCheck("rule_following", rule_following, f">= {MIN_RULE_FOLLOWING:.0%}",
                       rule_following >= MIN_RULE_FOLLOWING)
        )  # fmt: skip
    return checks
