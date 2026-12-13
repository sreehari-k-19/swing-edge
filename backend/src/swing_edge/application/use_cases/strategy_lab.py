"""Use case: run one lab trial end to end (ADR 0007, research only).

Budget check, walk-forward on the v2 windows with v2 as baseline, gate table, trial log.
Nothing here writes cards, signals, alerts or journal rows.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.lab_data import lab_inputs_from
from swing_edge.application.backtest.lab_validation import LabResult, lab_checks, lab_walk_forward
from swing_edge.application.backtest.momentum import MomentumConfig
from swing_edge.application.ports.models import TrialLog
from swing_edge.application.ports.repositories import (
    DeliveryRepository,
    EventRepository,
    NewsRepository,
)
from swing_edge.application.use_cases.lab_trials import trial_counts, trials_used
from swing_edge.core.errors import MissingDataError
from swing_edge.domain.journal.stats import max_drawdown
from swing_edge.domain.lab.report import YearRow, trial_report
from swing_edge.domain.lab.score import LabInputs, pump_flags
from swing_edge.domain.lab.spec import Block, Filter, StrategySpec, spec_hash
from swing_edge.domain.lab.trials import LabTrial, TrialSource, quarter_start
from swing_edge.domain.market.events import EventKind
from swing_edge.domain.portfolio.stats import GateCheck, portfolio_stats

MOOD_DAYS = 30
RESULTS_DAYS = 10  # Filter.NO_RESULTS_10D
MIN_NEWS_COVERAGE = 0.95  # ADR 0007 (L0): news block only with >= 95% FinBERT coverage


@dataclass(frozen=True, slots=True)
class LabSources:
    news: NewsRepository
    events: EventRepository
    log: TrialLog
    delivery: DeliveryRepository | None = None  # needed only for Filter.NO_PUMP


@dataclass(frozen=True, slots=True)
class LabReport:
    spec: StrategySpec
    key: str
    result: LabResult
    checks: tuple[GateCheck, ...]
    trial: LabTrial
    used: tuple[int, int]  # (counted this quarter, budget)
    benchmark_oos: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)


def lab_inputs_for(
    spec: StrategySpec,
    data: BacktestData,
    sources: LabSources,
    *,
    vix: pd.Series,
    nifty: pd.Series,
) -> LabInputs:
    """Lab inputs from the backtest data, plus news and results panels if the spec uses them."""
    blocks = {b.block for b in spec.blocks} | {b.block for _, bs in spec.group_weights for b in bs}
    base = lab_inputs_from(data, vix=vix, nifty=nifty)
    days = pd.Index(base.base.closes.index)
    mood = None
    if Block.NEWS_MOOD_30D in blocks:
        total, scored = sources.news.counts()
        if not total or scored / total < MIN_NEWS_COVERAGE:
            raise MissingDataError(
                f"news mood needs >= {MIN_NEWS_COVERAGE:.0%} FinBERT coverage, have "
                f"{scored}/{total}; run `ai sentiment` first"
            )
        frame = sources.news.score_frame(days[0] - timedelta(days=MOOD_DAYS), days[-1])
        mood = news_mood_panel(frame, days, list(base.base.closes.columns))
    soon = None
    if Filter.NO_RESULTS_10D in spec.filters:
        events = sources.events.events_between(days[0], days[-1] + timedelta(days=RESULTS_DAYS))
        results = [
            (e.symbol, e.event_date, e.known_from) for e in events if e.kind is EventKind.RESULTS
        ]
        soon = results_soon_panel(results, days, list(base.base.closes.columns))
    pump = None
    if Filter.NO_PUMP in spec.filters:
        if sources.delivery is None:
            raise MissingDataError("delivery data not connected (NO_PUMP)")
        pump = _pump_panel(data, base.base.closes, sources.delivery)
    return LabInputs(base.base, news_mood=mood, results_soon=soon, pump=pump)


def _pump_panel(
    data: BacktestData, closes: pd.DataFrame, delivery: DeliveryRepository
) -> pd.DataFrame:
    volumes = pd.DataFrame(
        {s: f["volume"] for s, f in data.bars.items() if "volume" in f}
    ).reindex_like(closes)
    frame = delivery.delivery_frame(closes.index[0], closes.index[-1])
    pct = frame.pivot_table(index="trade_date", columns="symbol", values="delivery_pct")
    return pump_flags(closes, volumes, pct)


def news_mood_panel(frame: pd.DataFrame, days: pd.Index, symbols: Sequence[str]) -> pd.DataFrame:
    """Mean FinBERT score of each stock's filings known in the last 30 calendar days."""
    if frame.empty:
        return pd.DataFrame(index=days, columns=list(symbols), dtype=float)
    frame = frame[frame["symbol"].isin(symbols)]
    calendar = pd.date_range(days[0] - timedelta(days=MOOD_DAYS), days[-1], freq="D").date
    sums = frame.pivot_table(index="known_from", columns="symbol", values="score", aggfunc="sum")
    counts = frame.pivot_table(
        index="known_from", columns="symbol", values="score", aggfunc="count"
    )
    sums = sums.reindex(index=calendar, columns=list(symbols)).fillna(0.0)
    counts = counts.reindex(index=calendar, columns=list(symbols)).fillna(0.0)
    window = f"{MOOD_DAYS}D"
    s = sums.set_axis(pd.to_datetime(sums.index)).rolling(window).sum()
    c = counts.set_axis(pd.to_datetime(counts.index)).rolling(window).sum()
    mood = (s / c.where(c > 0)).set_axis(calendar)
    return mood.reindex(index=list(days))


def results_soon_panel(
    results: Sequence[tuple[str, date, date]], days: pd.Index, symbols: Sequence[str]
) -> pd.DataFrame:
    """True where a results date, already announced, falls within the next 10 days."""
    panel = pd.DataFrame(False, index=days, columns=list(symbols))
    known = set(symbols)
    for symbol, event_day, known_from in results:
        if symbol not in known:
            continue
        for d in days:
            if known_from <= d < event_day and (event_day - d).days <= RESULTS_DAYS:
                panel.at[d, symbol] = True
    return panel


@dataclass(frozen=True, slots=True)
class TrialRequest:
    spec: StrategySpec
    source: TrialSource
    source_detail: str
    today: date  # market date (passed in: no clock reads here)
    now: datetime  # UTC timestamp for the log


def run_lab_trial(
    request: TrialRequest,
    data: BacktestData,
    inputs: LabInputs,
    benchmark: pd.Series,
    log: TrialLog,
    *,
    variants: dict[str, StrategySpec] | None = None,
) -> LabReport:
    """Budget, walk-forward, gate, log. Raises `TrialBudgetError` before any work if over budget."""
    spec, key = request.spec, spec_hash(request.spec)
    counted = trial_counts(log, key, request.source, request.today)
    n_trials = len(log.counted_since(quarter_start(request.today))) + int(counted)
    result = lab_walk_forward(data, inputs, spec, MomentumConfig(), variants)
    checks = tuple(lab_checks(result, benchmark, max(1, n_trials)))
    oos = portfolio_stats(result.oos)
    dsr = next((c.value for c in checks if c.name == "deflated_sharpe"), None)
    passed = all(c.passed for c in checks)
    verdict = "candidate" if passed else "fail"
    if request.source is TrialSource.BASELINE:
        verdict = "baseline"
    trial = LabTrial(
        request.now, key, spec.name, request.source, request.source_detail, counted,
        oos.cagr, oos.sharpe, max_drawdown(result.oos), portfolio_stats(result.v2_oos).cagr, dsr,
        verdict,
    )  # fmt: skip
    log.append(trial)
    bench_oos = benchmark.loc[result.oos.index[0] : result.oos.index[-1]]
    return LabReport(spec, key, result, checks, trial, trials_used(log, request.today), bench_oos)


def report_markdown(report: LabReport) -> str:
    """The trial report (L8) as Markdown."""
    years = [
        YearRow(w.test_year, w.chosen, w.spec_return, w.v2_return) for w in report.result.windows
    ]
    stats = (
        portfolio_stats(report.result.oos),
        portfolio_stats(report.result.v2_oos),
        portfolio_stats(report.benchmark_oos),
    )
    return trial_report(
        report.spec,
        report.key,
        run_at=report.trial.run_at,
        source=report.trial.source_detail,
        years=years,
        stats=stats,
        checks=report.checks,
        verdict=report.trial.verdict,
        used=report.used,
    )
