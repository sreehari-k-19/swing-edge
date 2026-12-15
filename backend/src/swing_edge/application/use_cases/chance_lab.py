"""Use case: one v3 lab trial (ADR 0011). Budget, walk-forward, Gate v3, trial log.

Research only: nothing here writes cards, alerts, paper or journal rows.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from functools import partial

import pandas as pd

from swing_edge.application.backtest.chance import ChanceConfig
from swing_edge.application.backtest.chance_data import chance_data_for, leader_scores
from swing_edge.application.backtest.chance_validation import (
    ChanceWalk,
    chance_checks,
    chance_walk_forward,
)
from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.ports.models import TrialLog
from swing_edge.application.use_cases.lab_trials import trial_counts, trials_used
from swing_edge.domain.chance.spec import ChanceSpec, spec_hash, spec_variants
from swing_edge.domain.journal.stats import max_drawdown
from swing_edge.domain.lab.trials import LabTrial, TrialSource
from swing_edge.domain.portfolio.stats import GateCheck, portfolio_stats


@dataclass(frozen=True, slots=True)
class ChanceRequest:
    spec: ChanceSpec
    source: TrialSource
    source_detail: str
    today: date  # market date (passed in: no clock reads here)
    now: datetime  # UTC timestamp for the log


@dataclass(frozen=True, slots=True)
class ChanceReport:
    spec: ChanceSpec
    key: str
    walk: ChanceWalk
    checks: tuple[GateCheck, ...]
    used: tuple[int, int]

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)


def run_chance_trial(
    request: ChanceRequest,
    data: BacktestData,
    sectors: Mapping[str, str],
    benchmark: pd.Series,
    log: TrialLog,
) -> ChanceReport:
    """Raises `TrialBudgetError` before any work if the quarter's budget is used."""
    spec, key = request.spec, spec_hash(request.spec)
    counted = trial_counts(log, key, request.source, request.today)
    build = partial(chance_data_for, data, scores=leader_scores(data), sectors=sectors)
    walk = chance_walk_forward(
        data, spec_variants(spec), build, ChanceConfig(rule=spec.exit_rule())
    )
    checks = tuple(chance_checks(walk, benchmark))
    oos = portfolio_stats(walk.oos)
    verdict = "candidate" if all(c.passed for c in checks) else "fail"
    log.append(
        LabTrial(
            request.now,
            key,
            spec.name,
            request.source,
            request.source_detail,
            counted,
            oos.cagr,
            oos.sharpe,
            max_drawdown(walk.oos),
            portfolio_stats(walk.v2_oos).cagr,
            None,
            verdict,
        )
    )
    return ChanceReport(spec, key, walk, checks, trials_used(log, request.today))


def report_markdown(report: ChanceReport) -> str:
    """The Gate v3 report: years, totals, checks."""
    lines = [
        f"# v3 trial: {report.spec.name} [{report.key}]",
        "",
        "| Year | Picked | v3 | v2 | Trades | Mean R |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {w.test_year} | {w.chosen} | {w.return_pct:+.1%} | {w.v2_return:+.1%} "
        f"| {w.trades} | {w.mean_r:+.2f} |"
        for w in report.walk.windows
    ]
    lines += ["", "| Out of sample | CAGR | Sharpe | Max drawdown |", "|---|---|---|---|"]
    for label, equity in (("v3", report.walk.oos), ("momentum v2", report.walk.v2_oos)):
        s = portfolio_stats(equity)
        lines.append(f"| {label} | {s.cagr:.1%} | {s.sharpe:.2f} | {s.max_drawdown:.1%} |")
    lines += ["", "| Check | Value | Needs | Result |", "|---|---|---|---|"]
    lines += [
        f"| {c.name} | {c.value:.3f} | {c.required} | {'PASS' if c.passed else 'FAIL'} |"
        for c in report.checks
    ]
    used, budget = report.used
    lines += [
        "",
        f"Verdict: {'PASS' if report.passed else 'FAIL'}. Trials this quarter: {used}/{budget}.",
    ]
    return "\n".join(lines) + "\n"
