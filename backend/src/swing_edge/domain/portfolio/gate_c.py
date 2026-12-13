"""Gate C for v2 (paper trading vs backtest). Pure.

ASSUMPTION (confirmed by the user 2026-12-13): the spec's "paper vs backtest within 30%"
applied to portfolio returns over the same days, with a 2-point floor while returns are
small; real fills may cost at most 20 bps vs the card on average (the model assumes 10).
"""

from dataclasses import dataclass

MIN_MONTHS = 2  # spec: 2-3 months of paper trading
RELATIVE_TOLERANCE = 0.30  # spec: within 30%
ABSOLUTE_FLOOR = 0.02  # small returns: allow 2 percentage points
MAX_SLIPPAGE_BPS = 20.0


@dataclass(frozen=True, slots=True)
class GateCCheck:
    name: str
    value: float
    required: str
    passed: bool


def gate_c_v2(
    months: float, paper_return: float, backtest_return: float, slippage_bps: float | None
) -> list[GateCCheck]:
    gap = abs(paper_return - backtest_return)
    allowed = max(RELATIVE_TOLERANCE * abs(backtest_return), ABSOLUTE_FLOOR)
    checks = [
        GateCCheck("months", months, f">= {MIN_MONTHS}", months >= MIN_MONTHS),
        GateCCheck("return_gap", gap, f"<= {allowed:.1%}", gap <= allowed),
    ]
    if slippage_bps is None:
        checks.append(GateCCheck("slippage_bps", 0.0, "real fills logged", False))
    else:
        checks.append(
            GateCCheck("slippage_bps", slippage_bps, f"<= {MAX_SLIPPAGE_BPS:.0f}",
                       slippage_bps <= MAX_SLIPPAGE_BPS)
        )  # fmt: skip
    return checks
