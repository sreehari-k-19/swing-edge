"""Lab gate (ADR 0007): v2 Gate B, plus beat momentum v2, deflated Sharpe and stability. Pure.

Deflated Sharpe ratio (Bailey and López de Prado, 2014): the probability that the true
Sharpe is above the best Sharpe that luck alone would give after `n_trials` tries.
Sharpe here is per period (monthly), not annualised.
"""

import math
from statistics import NormalDist

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.portfolio.stats import GateCheck, PortfolioStats, gate_b_v2

MIN_DSR = 0.95  # ADR 0007 (L0): user approved
EULER_GAMMA = 0.5772156649015329
_N = NormalDist()


def expected_max_sharpe(n_trials: int, n_obs: int) -> float:
    """Best per-period Sharpe expected by luck among `n_trials` tries with true Sharpe 0.

    The spread of a Sharpe estimate under the null is taken as sqrt(1 / n_obs).
    """
    if n_trials <= 1:
        return 0.0
    spread = math.sqrt(1 / n_obs)
    return spread * (
        (1 - EULER_GAMMA) * _N.inv_cdf(1 - 1 / n_trials)
        + EULER_GAMMA * _N.inv_cdf(1 - 1 / (n_trials * math.e))
    )


def deflated_sharpe(sharpe: float, n_trials: int, n_obs: int, skew: float, kurt: float) -> float:
    """Probability (0..1) that the true per-period Sharpe beats luck after `n_trials` tries."""
    if n_trials < 1 or n_obs < 2:  # noqa: PLR2004 - one trial, two observations at least
        raise InvalidModelError(f"need n_trials >= 1 and n_obs >= 2, got {n_trials}, {n_obs}")
    bar = expected_max_sharpe(n_trials, n_obs)
    spread = math.sqrt(max(1e-12, 1 - skew * sharpe + (kurt - 1) / 4 * sharpe * sharpe))
    return _N.cdf((sharpe - bar) * math.sqrt(n_obs - 1) / spread)


def lab_gate(
    spec: PortfolioStats,
    momentum_v2: PortfolioStats,
    benchmark: PortfolioStats,
    mc: tuple[float, float],
    *,
    dsr: float,
    stable: bool,
) -> list[GateCheck]:
    """All v2 Gate B checks vs the benchmark, then the lab's three extra checks.

    `mc` = (spec, benchmark) Monte Carlo 95% drawdowns.
    """
    extra = spec.cagr - momentum_v2.cagr
    return [
        *gate_b_v2(spec, benchmark, mc[0], mc[1]),
        GateCheck("beats_momentum_v2", extra, f"> 0 (v2 CAGR {momentum_v2.cagr:.1%})", extra > 0),
        GateCheck("deflated_sharpe", dsr, f">= {MIN_DSR}", dsr >= MIN_DSR),
        GateCheck("stable_at_20pct", float(stable), "every variant beats the benchmark", stable),
    ]
