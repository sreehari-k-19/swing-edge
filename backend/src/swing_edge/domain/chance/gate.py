"""Gate v3 (ADR 0011, docs/phase-v3-chance-swing.md "Gate v3"). Pure."""

from collections.abc import Mapping, Sequence

from swing_edge.domain.portfolio.stats import MIN_SHARPE, GateCheck, PortfolioStats

MIN_EDGE_YEAR_SHARE = 6 / 9  # plan v3: edge per trade after costs > 0 in 6 of 9 test years


def edge_year_share(r_by_year: Mapping[int, Sequence[float]]) -> float:
    """Share of test years whose mean R after costs is above zero; a year without trades fails."""
    if not r_by_year:
        return 0.0
    good = sum(1 for rs in r_by_year.values() if rs and sum(rs) / len(rs) > 0)
    return good / len(r_by_year)


def gate_v3(
    strategy: PortfolioStats,
    momentum_v2: PortfolioStats,
    mc: tuple[float, float],
    *,
    edge_share: float,
    stable: bool,
) -> list[GateCheck]:
    """`mc` = (v3, benchmark) Monte Carlo 95% drawdowns."""
    extra = strategy.cagr - momentum_v2.cagr
    sharpe_ok = strategy.sharpe > MIN_SHARPE and strategy.sharpe > momentum_v2.sharpe
    return [
        GateCheck("beats_v2_cagr", extra, f"> 0 (v2 CAGR {momentum_v2.cagr:.1%})", extra > 0),
        GateCheck(
            "sharpe",
            strategy.sharpe,
            f"> {MIN_SHARPE} and > v2 {momentum_v2.sharpe:.2f}",
            sharpe_ok,
        ),
        GateCheck("mc_drawdown_p95", mc[0], f"< benchmark {mc[1]:.1%}", mc[0] < mc[1]),
        GateCheck("edge_years", edge_share, ">= 6 of 9", edge_share >= MIN_EDGE_YEAR_SHARE),
        GateCheck("stable_at_20pct", float(stable), "every variant beats the benchmark", stable),
    ]
