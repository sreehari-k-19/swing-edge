"""Markdown report for one lab trial (ADR 0007 step L8). Pure."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from swing_edge.domain.lab.spec import StrategySpec, spec_to_dict
from swing_edge.domain.portfolio.stats import GateCheck, PortfolioStats


@dataclass(frozen=True, slots=True)
class YearRow:
    year: int
    chosen: str
    spec_return: float
    v2_return: float


def _stats_row(label: str, s: PortfolioStats) -> str:
    return (
        f"| {label} | {s.cagr:+.1%} | {s.sharpe:.2f} | {s.max_drawdown:.1%} | "
        f"{s.profitable_years}/{s.years} |"
    )


def trial_report(
    spec: StrategySpec,
    key: str,
    *,
    run_at: datetime,
    source: str,
    years: Sequence[YearRow],
    stats: tuple[PortfolioStats, PortfolioStats, PortfolioStats],
    checks: Sequence[GateCheck],
    verdict: str,
    used: tuple[int, int],
) -> str:
    """`stats` = (spec, momentum v2, Nifty 200), all out-of-sample on the same years."""
    spec_stats, v2_stats, bench_stats = stats
    lines = [
        f"# Lab trial: {spec.name}",
        "",
        f"- Verdict: **{verdict.upper()}** (research only: a pass makes a candidate, not a rule)",
        f"- Spec hash: `{key}` · source: {source} · run: {run_at:%Y-%m-%d %H:%M} UTC",
        f"- Trials this quarter: {used[0]}/{used[1]}",
        f"- Idea: {spec.idea or '-'}",
        "",
        "## Out-of-sample results (same test years)",
        "",
        "| | CAGR | Sharpe | Max drawdown | Profitable years |",
        "|---|---|---|---|---|",
        _stats_row("This spec", spec_stats),
        _stats_row("Momentum v2", v2_stats),
        _stats_row("Nifty 200", bench_stats),
        "",
        "## Year by year",
        "",
        "| Year | Spec | Momentum v2 | Variant used |",
        "|---|---|---|---|",
        *(f"| {y.year} | {y.spec_return:+.1%} | {y.v2_return:+.1%} | {y.chosen} |" for y in years),
        "",
        "## Gate",
        "",
        "| Check | Value | Needs | Result |",
        "|---|---|---|---|",
        *(
            f"| {c.name} | {c.value:.3f} | {c.required} | {'PASS' if c.passed else 'FAIL'} |"
            for c in checks
        ),
        "",
        "## Spec",
        "",
        "```json",
        json.dumps(spec_to_dict(spec), indent=2),
        "```",
        "",
        "Costs included. Walk-forward: 3 training years, then the next test year.",
    ]
    return "\n".join(lines)
