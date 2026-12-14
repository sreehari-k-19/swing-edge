"""`swing-edge lab ...`: the AI strategy lab (ADR 0007, research only). Wiring and output."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.prepare import Stores, prepare_backtest_data
from swing_edge.application.use_cases.propose_spec import propose_spec
from swing_edge.application.use_cases.strategy_lab import (
    LabReport,
    LabSources,
    TrialRequest,
    lab_inputs_for,
    report_markdown,
    run_lab_trial,
)
from swing_edge.core.clock import SystemClock, market_date
from swing_edge.core.config import get_settings
from swing_edge.core.errors import InvalidModelError, MissingDataError, TrialBudgetError
from swing_edge.domain.lab.spec import (
    Block,
    Filter,
    StrategySpec,
    WeightedBlock,
    momentum_v2_spec,
    spec_from_dict,
    spec_hash,
    spec_to_dict,
)
from swing_edge.domain.lab.trials import TrialSource
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, NIFTY_200
from swing_edge.domain.portfolio.stats import portfolio_stats
from swing_edge.entrypoints.jobs.analysts import build_proposers
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.lab_trials import CsvTrialLog, tried_specs
from swing_edge.infrastructure.persistence.repositories import (
    SqlBanRepository,
    SqlDeliveryRepository,
    SqlEventRepository,
    SqlIndexRepository,
    SqlNewsRepository,
    SqlPriceRepository,
    SqlUniverseRepository,
)

lab_app = typer.Typer(help="AI strategy lab (research only, ADR 0007).", no_args_is_help=True)
DATE_FMT = "%Y-%m-%d"
DEFAULT_START = "2016-01-01"
WARM_UP = timedelta(days=420)


def _trial_log() -> CsvTrialLog:
    return CsvTrialLog(get_settings().data_dir / "review" / "lab_trials.csv")


@lab_app.command("example")
def lab_example() -> None:
    """Print an example spec file to copy and edit (then: swing-edge lab run FILE)."""
    spec = StrategySpec(
        name="Calm momentum",
        idea="momentum, but prefer calmer stocks still in an uptrend",
        blocks=(WeightedBlock(Block.MOM_6_1, 1.0), WeightedBlock(Block.VOL_60, -0.4)),
        filters=(Filter.ABOVE_DMA200,),
    )
    typer.echo(json.dumps(spec_to_dict(spec), indent=2))


@lab_app.command("propose")
def lab_propose(
    idea: Annotated[str, typer.Argument(help='The idea in plain words, e.g. "momentum but calm".')],
) -> None:
    """Ask the AI (Gemini, then Ollama) to turn an idea into a spec file. Proposes, never runs."""
    proposers = build_proposers(get_settings())
    if not proposers:
        typer.echo("No AI model configured. Write a spec by hand: swing-edge lab example", err=True)
        raise typer.Exit(code=1)
    lab = get_settings().data_dir / "lab"
    tried = tried_specs(_trial_log().all(), [lab / "specs", lab / "ideas"])
    found = propose_spec(idea, proposers, tried)
    if found is None:
        typer.echo(
            "No model answered with a valid spec (is Ollama open, or a Gemini key set?). "
            "The manual path still works: swing-edge lab example",
            err=True,
        )
        raise typer.Exit(code=1)
    spec, model = found.spec, found.model
    path = _save_spec(spec, proposed_by=model)
    typer.echo(json.dumps(spec_to_dict(spec), indent=2))
    if found.repeat_of:
        typer.echo(
            f"Note: same rules as the earlier trial '{found.repeat_of}'. Running it again only "
            "repeats that test (no new trial counted this quarter); try a different idea."
        )
    typer.echo(f"Proposed by {model}. Saved: {path}\nTest it: swing-edge lab run {path}")


@lab_app.command("run")
def lab_run(
    spec_file: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Spec JSON file.")],
    start: Annotated[str, typer.Option(help="First day, YYYY-MM-DD.")] = DEFAULT_START,
    end: Annotated[str | None, typer.Option(help="Last day (default: latest data).")] = None,
) -> None:
    """Test one spec: budget check, walk-forward vs momentum v2, gate table, trial log."""
    try:
        data = json.loads(spec_file.read_text())
        spec = spec_from_dict(data)
    except (InvalidModelError, json.JSONDecodeError) as exc:
        typer.echo(f"Bad spec file: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    proposed_by = data.get("proposed_by") if isinstance(data, dict) else None
    _save_spec(spec, proposed_by=proposed_by)
    if proposed_by:
        _run(spec, TrialSource.LLM, f"llm:{proposed_by}", start, end)
    else:
        _run(spec, TrialSource.MANUAL, "manual", start, end)


@lab_app.command("baseline")
def lab_baseline(
    start: Annotated[str, typer.Option(help="First day, YYYY-MM-DD.")] = DEFAULT_START,
    end: Annotated[str | None, typer.Option(help="Last day (default: latest data).")] = None,
) -> None:
    """Momentum v2 as a spec (no variants), logged as the baseline and never counted."""
    spec = momentum_v2_spec()
    _run(spec, TrialSource.BASELINE, "baseline", start, end, variants={"base": spec})


@lab_app.command("trials")
def lab_trials(limit: Annotated[int, typer.Option(min=1, help="How many to show.")] = 20) -> None:
    """The trial log, newest first."""
    trials = _trial_log().all()
    if not trials:
        typer.echo("No lab trials yet. Try: swing-edge lab baseline")
        return
    for t in reversed(trials[-limit:]):
        cagr = "-" if t.oos_cagr is None else f"{t.oos_cagr:+.1%}"
        v2 = "-" if t.v2_cagr is None else f"{t.v2_cagr:+.1%}"
        counted = "counted" if t.counted else "free"
        typer.echo(
            f"{t.run_at:%Y-%m-%d %H:%M} {t.verdict:9s} {t.name[:28]:28s} OOS {cagr} vs v2 {v2}"
            f"  [{t.source.value}, {counted}, {t.spec_hash}]"
        )


def _run(
    spec: StrategySpec,
    source: TrialSource,
    detail: str,
    start: str,
    end: str | None,
    *,
    variants: dict[str, StrategySpec] | None = None,
) -> None:
    settings, clock = get_settings(), SystemClock()
    sessions = make_session_factory(make_engine(settings.database_url))
    prices, indices = SqlPriceRepository(sessions), SqlIndexRepository(sessions)
    first = datetime.strptime(start, DATE_FMT).date()  # noqa: DTZ007 - a market date
    last = datetime.strptime(end, DATE_FMT).date() if end else prices.latest_trade_date()  # noqa: DTZ007
    if last is None:
        typer.echo("No price data.", err=True)
        raise typer.Exit(code=1)
    sources = LabSources(
        SqlNewsRepository(sessions),
        SqlEventRepository(sessions),
        _trial_log(),
        SqlDeliveryRepository(sessions),
    )
    stores = Stores(
        prices,
        SqlUniverseRepository(sessions),
        indices,
        SqlEventRepository(sessions),
        SqlBanRepository(sessions),
    )
    typer.echo(f"Loading {first} to {last} (a few minutes on the full history)...")
    data = prepare_backtest_data(stores, first, last)
    try:
        inputs = lab_inputs_for(
            spec,
            data,
            sources,
            vix=_index(indices, INDIA_VIX, first - WARM_UP, last),
            nifty=_index(indices, NIFTY_50, first - WARM_UP, last),
        )
        request = TrialRequest(spec, source, detail, market_date(clock.now()), datetime.now(UTC))
        report = run_lab_trial(
            request,
            data,
            inputs,
            _benchmark(indices, data, first, last),
            sources.log,
            variants=variants,
        )
    except (TrialBudgetError, MissingDataError, InvalidModelError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    _echo_report(report)
    path = _save_report(report)
    typer.echo(f"Report: {path}")


def _save_report(report: LabReport) -> Path:
    folder = get_settings().data_dir / "lab" / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{report.key}-{report.trial.run_at:%Y%m%d-%H%M%S}.md"
    path.write_text(report_markdown(report))
    return path


def _index(indices: SqlIndexRepository, name: str, start: date, end: date) -> pd.Series:
    bars = indices.get_bars(name, start, end)
    return pd.Series({b.trade_date: b.close for b in bars}, dtype=float)


def _benchmark(
    indices: SqlIndexRepository, data: BacktestData, start: date, end: date
) -> pd.Series:
    return _index(indices, NIFTY_200, start, end).reindex(list(data.days)).ffill().dropna()


def _save_spec(spec: StrategySpec, proposed_by: str | None = None) -> Path:
    folder = get_settings().data_dir / "lab" / "specs"
    folder.mkdir(parents=True, exist_ok=True)
    data = spec_to_dict(spec) | ({"proposed_by": proposed_by} if proposed_by else {})
    path = folder / f"{spec_hash(spec)}.json"
    path.write_text(json.dumps(data, indent=2))
    return path


def _echo_report(report: LabReport) -> None:
    typer.echo(f"{report.spec.name} [{report.key}] - {report.trial.source.value}")
    for w in report.result.windows:
        typer.echo(
            f"  {w.test_year}: spec {w.spec_return:+6.1%} ({w.chosen}) | "
            f"momentum v2 {w.v2_return:+6.1%}"
        )
    for label, equity in (("spec OOS", report.result.oos), ("v2 OOS", report.result.v2_oos)):
        s = portfolio_stats(equity)
        typer.echo(
            f"{label:>9}: CAGR {s.cagr:6.1%}  Sharpe {s.sharpe:4.2f}  "
            f"maxDD {s.max_drawdown:5.1%}  profitable {s.profitable_years}/{s.years}"
        )
    typer.echo("Lab gate:")
    for c in report.checks:
        typer.echo(
            f"  {'PASS' if c.passed else 'FAIL'} {c.name}: {c.value:.3f} (needs {c.required})"
        )
    used, budget = report.used
    verdict = report.trial.verdict.upper()
    typer.echo(f"Verdict: {verdict}. Trials this quarter: {used}/{budget}. Research only.")
