"""`swing-edge` command line. Commands parse input, call one function, report the result."""

import csv
import sqlite3
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer
from sqlalchemy.orm import Session, sessionmaker

from swing_edge.application.backtest.engine import (
    BacktestConfig,
    BacktestData,
    EntryMode,
    run_backtest,
)
from swing_edge.application.backtest.momentum import MomentumConfig, run_momentum
from swing_edge.application.backtest.momentum_validation import (
    config_walk_forward,
    drawdown_configs,
    momentum_variants,
    momentum_walk_forward,
    run_on,
)
from swing_edge.application.backtest.prepare import Stores, prepare_backtest_data
from swing_edge.application.backtest.rerank_validation import (
    RerankResult,
    better_years,
    variant_results,
)
from swing_edge.application.backtest.study import run_study
from swing_edge.application.backtest.walk_forward import (
    stability,
    stability_variants,
    walk_forward,
)
from swing_edge.application.use_cases.adjust_prices import adjust_prices
from swing_edge.application.use_cases.ai_dataset import DatasetStores, momentum_dataset
from swing_edge.application.use_cases.ai_picks import (
    PickScorecard,
    PickStores,
    make_pick_list,
    pick_scorecard,
)
from swing_edge.application.use_cases.ai_plans import PlanScorecard, make_plan, plan_scorecard
from swing_edge.application.use_cases.alerts import entry_check, momentum_ranks, morning_reminder
from swing_edge.application.use_cases.backfill_indices import backfill_indices
from swing_edge.application.use_cases.build_universe import build_universe
from swing_edge.application.use_cases.collect_flows import collect_flows
from swing_edge.application.use_cases.collect_news import collect_news, news_symbols
from swing_edge.application.use_cases.daily_summary import summary_text
from swing_edge.application.use_cases.explain_card import (
    ExplainStores,
    card_reasons,
    reasons_text,
)
from swing_edge.application.use_cases.ingest_prices import (
    IngestReport,
    ingest_bans,
    ingest_bhavcopy,
    ingest_delivery,
    ingest_indices,
)
from swing_edge.application.use_cases.load_events import load_events
from swing_edge.application.use_cases.news_checks import (
    NewsCheckStores,
    checks_text,
    inputs_for,
    run_checks,
    run_news_checks,
)
from swing_edge.application.use_cases.paper import (
    gate_c_backtest_config,
    make_card,
    paper_report,
    paper_status,
)
from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.application.use_cases.score_news import score_news
from swing_edge.application.use_cases.snapshot_fundamentals import snapshot_fundamentals
from swing_edge.application.use_cases.snapshot_surveillance import snapshot_surveillance
from swing_edge.application.use_cases.symbol_news import news_text, symbol_news
from swing_edge.application.use_cases.validate_data import validate_day, validate_range
from swing_edge.core.clock import SystemClock, market_date
from swing_edge.core.config import Settings, get_settings
from swing_edge.core.errors import ConfigError, DataSourceError
from swing_edge.core.log import configure_logging, get_logger
from swing_edge.domain.ai.picks import pick_list_text
from swing_edge.domain.ai.plan import plan_text
from swing_edge.domain.ai.ranker import DEFAULT_RANKER, gate_ai1, ranker_variants
from swing_edge.domain.journal.fills import Fill
from swing_edge.domain.journal.stats import PerformanceStats, r_stats
from swing_edge.domain.journal.validation import gate_b, monte_carlo
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, NIFTY_200, is_equity_isin
from swing_edge.domain.portfolio.momentum import DEFAULT_MOMENTUM
from swing_edge.domain.portfolio.rebalance import RebalanceCard
from swing_edge.domain.portfolio.stats import (
    PortfolioStats,
    gate_b_v2,
    mc_drawdown,
    monthly_returns,
    portfolio_stats,
    yearly_returns,
)
from swing_edge.domain.risk.costs import CostModel
from swing_edge.domain.signals.breakout import DEFAULT_BREAKOUT
from swing_edge.domain.signals.rs_leader import DEFAULT_RS
from swing_edge.domain.signals.setups import SetupParams
from swing_edge.domain.signals.trend_pullback import DEFAULT_PARAMS
from swing_edge.entrypoints.api.app import create_app
from swing_edge.entrypoints.cli.chance import chance_app
from swing_edge.entrypoints.cli.lab import lab_app
from swing_edge.entrypoints.cli.v21 import v1_guard_report, v21_report
from swing_edge.entrypoints.cli.veto import ai_veto_cmd
from swing_edge.entrypoints.jobs.analysts import build_analysts, build_pickers, build_planners
from swing_edge.entrypoints.jobs.daily import run_daily
from swing_edge.entrypoints.upstox_wiring import backup_close_source, live_price_source
from swing_edge.infrastructure.ai.finbert import FinbertScorer
from swing_edge.infrastructure.ai.lightgbm_ranker import LightGbmRanker
from swing_edge.infrastructure.job_lock import job_lock
from swing_edge.infrastructure.market_data import yfinance_fundamentals, yfinance_splits
from swing_edge.infrastructure.market_data.http import ArchiveClient
from swing_edge.infrastructure.market_data.manual_actions import (
    read_confirmed_gaps,
    read_manual_actions,
    write_manual_template,
    write_suspects,
)
from swing_edge.infrastructure.market_data.nse_announcements import NseAnnouncementSource
from swing_edge.infrastructure.market_data.nse_bhavcopy import (
    CachedBhavcopySymbols,
    NseBhavcopySource,
)
from swing_edge.infrastructure.market_data.nse_corp_actions import NseCorporateActionSource
from swing_edge.infrastructure.market_data.nse_delivery import NseDeliverySource
from swing_edge.infrastructure.market_data.nse_events import NseEventSource
from swing_edge.infrastructure.market_data.nse_flows import NseFlowSource
from swing_edge.infrastructure.market_data.nse_indices import NseIndexSource
from swing_edge.infrastructure.market_data.nse_surveillance import (
    NseBanSource,
    NseSurveillanceSource,
)
from swing_edge.infrastructure.market_data.raw_cache import RawCache
from swing_edge.infrastructure.market_data.yfinance_indices import YFinanceIndexSource
from swing_edge.infrastructure.notifications.telegram import TelegramNotifier
from swing_edge.infrastructure.persistence import migrations
from swing_edge.infrastructure.persistence.backup import backup_sqlite, restore_backup
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlBanRepository,
    SqlCorporateActionRepository,
    SqlDeliveryRepository,
    SqlEventRepository,
    SqlFlowRepository,
    SqlFundamentalsRepository,
    SqlIndexRepository,
    SqlJobLog,
    SqlJournalRepository,
    SqlNewsCheckRepository,
    SqlNewsRepository,
    SqlPaperRepository,
    SqlPickListRepository,
    SqlPlanRepository,
    SqlPriceRepository,
    SqlSurveillanceRepository,
    SqlSymbolRepository,
    SqlUniverseRepository,
)
from swing_edge.infrastructure.reports import write_equity, write_issues, write_trades

app = typer.Typer(help="Swing Edge command line.", no_args_is_help=True)
db_app = typer.Typer(help="Database commands.", no_args_is_help=True)
data_app = typer.Typer(help="Market data commands.", no_args_is_help=True)
app.add_typer(db_app, name="db")
signals_app = typer.Typer(help="Signal and strategy commands.", no_args_is_help=True)
app.add_typer(data_app, name="data")
app.add_typer(signals_app, name="signals")
backtest_app = typer.Typer(help="Backtest commands.", no_args_is_help=True)
app.add_typer(backtest_app, name="backtest")
app.add_typer(lab_app, name="lab")
app.add_typer(chance_app, name="chance")
app.command("v21")(v21_report)
app.command("v1-guard")(v1_guard_report)
ai_app = typer.Typer(
    help="Phase 2 AI tools (optional `ai` group: make setup-ai).", no_args_is_help=True
)
ai_app.command("veto")(ai_veto_cmd)
app.add_typer(ai_app, name="ai")
paper_app = typer.Typer(help="v2 momentum paper trading (no real orders).", no_args_is_help=True)
app.add_typer(paper_app, name="paper")
journal_app = typer.Typer(help="Journal of your real fills (paper or live).", no_args_is_help=True)
app.add_typer(journal_app, name="journal")

NEWS_REFRESH = timedelta(minutes=15)  # on-demand news: refetch today if older than this
DATE_FMT = "%Y-%m-%d"
MIN_MARKS = 2  # a return needs two equity marks

log = get_logger(__name__)


@app.callback()
def _setup() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, json=settings.log_json)


@db_app.command("upgrade")
def db_upgrade(
    revision: Annotated[str, typer.Argument(help="Target revision.")] = "head",
) -> None:
    """Create or update the database schema."""
    migrations.upgrade(get_settings().database_url, revision)
    log.info("db_upgraded", revision=revision)


class SetupChoice(StrEnum):
    PULLBACK = "pullback"
    BREAKOUT = "breakout"
    RS_LEADER = "rs-leader"


def _setup_params(choice: SetupChoice) -> SetupParams:
    if choice is SetupChoice.BREAKOUT:
        return DEFAULT_BREAKOUT
    if choice is SetupChoice.RS_LEADER:
        return DEFAULT_RS
    return DEFAULT_PARAMS


class Dataset(StrEnum):
    ALL = "all"
    PRICES = "prices"
    INDICES = "indices"
    DELIVERY = "delivery"
    FNO_BAN = "fno-ban"


@data_app.command("load")
def load(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[
        datetime | None, typer.Option(formats=[DATE_FMT], help="Last day (default: today).")
    ] = None,
    what: Annotated[Dataset, typer.Option(help="Which dataset to load.")] = Dataset.ALL,
    min_interval: Annotated[
        float, typer.Option(min=0.5, help="Seconds between NSE requests.")
    ] = 1.0,
) -> None:
    """Download NSE daily files (bhavcopy, indices, delivery) and store them. Resumable."""
    settings = get_settings()
    clock = SystemClock()
    first, last = start.date(), (end.date() if end else market_date(clock.now()))
    sessions = make_session_factory(make_engine(settings.database_url))
    cache = RawCache(settings.data_dir / "raw")
    reports: list[IngestReport] = []
    with ArchiveClient(min_interval_s=min_interval) as client:
        if what in (Dataset.ALL, Dataset.PRICES):
            source = NseBhavcopySource(client, cache, clock)
            reports.append(ingest_bhavcopy(source, SqlPriceRepository(sessions), first, last))
        if what in (Dataset.ALL, Dataset.INDICES):
            indices = NseIndexSource(client, cache, clock)
            reports.append(ingest_indices(indices, SqlIndexRepository(sessions), first, last))
        if what in (Dataset.ALL, Dataset.DELIVERY):
            delivery = NseDeliverySource(client, cache, clock)
            reports.append(ingest_delivery(delivery, SqlDeliveryRepository(sessions), first, last))
        if what in (Dataset.ALL, Dataset.FNO_BAN):
            bans = NseBanSource(client, cache, clock)
            reports.append(ingest_bans(bans, SqlBanRepository(sessions), first, last))
    failed = [r for r in reports if not r.ok]
    for report in failed:
        typer.echo(f"{report.dataset}: {len(report.failed)} day(s) failed; run again.", err=True)
    if failed:
        raise typer.Exit(code=1)


@data_app.command("adjust")
def adjust(
    symbol: Annotated[
        list[str] | None, typer.Option(help="Only these symbols (repeatable).")
    ] = None,
    from_year: Annotated[int, typer.Option(help="First year of NSE actions to load.")] = 2015,
) -> None:
    """Load splits/bonuses (manual CSV > NSE > yfinance for unexplained gaps); write factors."""
    settings = get_settings()
    clock = SystemClock()
    sessions = make_session_factory(make_engine(settings.database_url))
    manual_csv = settings.data_dir / "manual" / "corp_actions.csv"
    review_csv = settings.data_dir / "review" / "corp_action_suspects.csv"
    write_manual_template(manual_csv)
    today = market_date(clock.now())
    with ArchiveClient() as client:
        exchange = NseCorporateActionSource(client, RawCache(settings.data_dir / "raw"), clock)
        known = read_manual_actions(manual_csv) + exchange.actions_between(
            date(from_year, 1, 1), today
        )
    fallback = yfinance_splits.YFinanceSplitSource(
        settings.data_dir / "raw" / "yfinance_splits",
        clock,
        fetch=yfinance_splits.fetch_yfinance_splits,
    )
    report = adjust_prices(
        SqlPriceRepository(sessions),
        SqlCorporateActionRepository(sessions),
        known,
        fallback,
        only=symbol,
    )
    confirmed = read_confirmed_gaps(settings.data_dir / "manual" / "confirmed_gaps.csv")
    write_suspects(review_csv, report.unexplained, confirmed)
    typer.echo(
        f"{report.symbols} symbols, {report.actions} actions applied "
        f"({report.auto_adjusted} auto from split-like gaps), "
        f"{report.crashes} crash-like gaps kept, "
        f"{len(report.unexplained)} unclear gaps to review in {review_csv}, "
        f"{len(report.source_failures)} source failures."
    )


@data_app.command("universe")
def universe(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[
        datetime | None, typer.Option(formats=[DATE_FMT], help="Last day (default: today).")
    ] = None,
) -> None:
    """Build the point-in-time universe (turnover >= ₹20 cr, close >= ₹50) per day."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    last = end.date() if end else market_date(SystemClock().now())
    report = build_universe(
        SqlPriceRepository(sessions),
        SqlUniverseRepository(sessions),
        SqlSymbolRepository(sessions),
        start.date(),
        last,
    )
    typer.echo(
        f"{report.days} days, members per day: min {report.min_members}, "
        f"median {report.median_members:.0f}, max {report.max_members}."
    )


@data_app.command("validate")
def validate(
    day: Annotated[
        datetime | None, typer.Option(formats=[DATE_FMT], help="One day (default: latest).")
    ] = None,
    start: Annotated[
        datetime | None, typer.Option(formats=[DATE_FMT], help="Range start: summary mode.")
    ] = None,
    end: Annotated[
        datetime | None, typer.Option(formats=[DATE_FMT], help="Range end (default: today).")
    ] = None,
    backup: Annotated[
        bool, typer.Option(help="Compare a sample with Upstox (yfinance if no token).")
    ] = True,
) -> None:
    """Check data quality. Exit code 1 if anything blocks signals."""
    settings = get_settings()
    clock = SystemClock()
    sessions = make_session_factory(make_engine(settings.database_url))
    prices, universe = SqlPriceRepository(sessions), SqlUniverseRepository(sessions)
    indices = SqlIndexRepository(sessions)
    review = settings.data_dir / "review"
    if start is not None:
        last = end.date() if end else market_date(clock.now())
        summary = validate_range(start.date(), last, prices, universe, indices)
        write_issues(review / f"validation_{start:%Y%m%d}_{last:%Y%m%d}.csv", summary.issues)
        typer.echo(
            f"{summary.days} days; missing universe candles {summary.missing_share:.3%} "
            f"({summary.missing_pairs}/{summary.expected_pairs}); "
            f"{len(summary.blocking_days)} blocking days."
        )
        blocking = bool(summary.blocking_days)
    else:
        target = day.date() if day else prices.latest_trade_date()
        if target is None:
            typer.echo("No price data.", err=True)
            raise typer.Exit(code=1)
        with backup_close_source(settings, sessions) as source:
            report = validate_day(
                target, prices, universe, indices, source if backup else None, now=clock.now()
            )
        write_issues(review / f"validation_{target:%Y%m%d}.csv", report.issues)
        errors = [i for i in report.issues if i.severity.value == "error"]
        typer.echo(f"{target}: {len(report.issues)} issues, {len(errors)} blocking.")
        for issue in errors:
            typer.echo(f"  BLOCKING {issue.kind.value}: {issue.detail}")
        blocking = report.blocking
    if blocking:
        raise typer.Exit(code=1)


@data_app.command("events")
def events(
    from_year: Annotated[int, typer.Option(help="First year to load.")] = 2015,
) -> None:
    """Load results dates, board meetings and ex-dates from NSE (point-in-time)."""
    settings = get_settings()
    clock = SystemClock()
    sessions = make_session_factory(make_engine(settings.database_url))
    cache = RawCache(settings.data_dir / "raw")
    with ArchiveClient() as client:
        corp_actions = NseCorporateActionSource(client, cache, clock)
        source = NseEventSource(client, cache, clock, corp_actions.raw_year)
        report = load_events(
            source, SqlEventRepository(sessions), from_year, market_date(clock.now()).year
        )
    typer.echo(f"{report.events} events for {len(report.years)} years.")
    if not report.ok:
        typer.echo(f"Failed years: {list(report.failed_years)}; run again.", err=True)
        raise typer.Exit(code=1)


@data_app.command("news")
def news(
    start: Annotated[
        datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD (e.g. 2016-01-01).")
    ],
) -> None:
    """Load NSE company filings as news, week by week (resumable: cached per window)."""
    settings, clock = get_settings(), SystemClock()
    sessions = make_session_factory(make_engine(settings.database_url))
    first, today = start.date(), market_date(clock.now())
    keep = news_symbols(SqlUniverseRepository(sessions), SqlPaperRepository(sessions), first, today)
    with ArchiveClient() as client:
        source = NseAnnouncementSource(client, RawCache(settings.data_dir / "raw"), clock)
        report = collect_news(source, SqlNewsRepository(sessions), keep, first, today)
    typer.echo(
        f"{report.windows} weeks, {report.fetched} filings seen, "
        f"{report.added} new for {len(keep)} universe stocks."
    )
    if not report.ok:
        typer.echo(f"Failed weeks: {list(report.failed)}; run again.", err=True)
        raise typer.Exit(code=1)


@ai_app.command("sentiment")
def ai_sentiment(
    limit: Annotated[int | None, typer.Option(min=1, help="Score at most this many.")] = None,
) -> None:
    """Score unscored news with FinBERT on this Mac (resumable)."""
    settings = get_settings()
    try:
        scorer = FinbertScorer(settings.finbert_model)
    except ConfigError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    repo = SqlNewsRepository(make_session_factory(make_engine(settings.database_url)))
    report = score_news(repo, scorer, limit)
    typer.echo(f"{report.scored} filings scored.")


@ai_app.command("dataset")
def ai_dataset(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First month-end.")],
    end: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="Last day.")],
) -> None:
    """Build the month-end training dataset for the re-ranker (CSV in data/ai/)."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    stores = DatasetStores(
        SqlPriceRepository(sessions), SqlUniverseRepository(sessions), SqlIndexRepository(sessions)
    )
    data = momentum_dataset(stores, start.date(), end.date(), DEFAULT_MOMENTUM)
    out = settings.data_dir / "ai" / "momentum_dataset.csv.gz"
    out.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(out, index=False)
    labelled = data["label"].notna()
    typer.echo(
        f"{len(data)} rows, {data['as_of'].nunique()} month-ends, "
        f"{int(labelled.sum())} with a label. Saved: {out}"
    )
    missing = data.drop(columns=["fwd_return", "label"]).isna().mean().sort_values(ascending=False)
    for name, share in missing.head(5).items():
        typer.echo(f"  missing {name}: {share:.1%}")


@ai_app.command("rerank-gate")
def ai_rerank_gate(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="Last day, YYYY-MM-DD.")],
) -> None:
    """Gate AI-1: LightGBM-re-ranked momentum vs plain momentum, walk-forward + stability."""
    try:
        LightGbmRanker(DEFAULT_RANKER)
    except ConfigError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    data = _backtest_data(start, end, SetupChoice.PULLBACK)
    stores = DatasetStores(
        SqlPriceRepository(sessions), SqlUniverseRepository(sessions), SqlIndexRepository(sessions)
    )
    dataset = momentum_dataset(stores, start.date(), end.date(), DEFAULT_MOMENTUM)
    variants = ranker_variants()
    results = variant_results(data, dataset, LightGbmRanker, variants, MomentumConfig())
    tried = _log_variants(settings.data_dir / "review" / "ai_variants.csv", results)
    _echo_rerank(results, tried)


def _log_variants(path: Path, results: dict[str, RerankResult]) -> int:
    """Append every variant run (overfitting guard); return how many distinct ever ran."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", newline="") as f:
        writer = csv.writer(f)
        if new:
            writer.writerow(["run_at", "variant", "rerank_cagr", "plain_cagr"])
        for name, r in results.items():
            stamp = datetime.now(UTC).isoformat(timespec="seconds")
            writer.writerow(
                [stamp, name, portfolio_stats(r.rerank).cagr, portfolio_stats(r.plain).cagr]
            )
    with path.open() as f:
        return len({row["variant"] for row in csv.DictReader(f)})


def _echo_rerank(results: dict[str, RerankResult], tried: int) -> None:
    base = results["base"]
    for y in base.years:
        mark = "better" if y.rerank_return > y.plain_return else "worse"
        typer.echo(
            f"  {y.year}: momentum {y.plain_return:+6.1%} | re-ranked {y.rerank_return:+6.1%}"
            f"  ({mark}; trained on {y.train_rows} rows)"
        )
    plain, rerank = portfolio_stats(base.plain), portfolio_stats(base.rerank)
    _echo_portfolio("momentum OOS", plain)
    _echo_portfolio("re-ranked OOS", rerank)
    stable = True
    for name, r in results.items():
        excess = portfolio_stats(r.rerank).cagr - portfolio_stats(r.plain).cagr
        stable &= excess > 0
        typer.echo(f"  variant {name:20s} excess CAGR vs momentum {excess:+6.2%}")
    mc = (mc_drawdown(monthly_returns(base.rerank)), mc_drawdown(monthly_returns(base.plain)))
    typer.echo(f"Gate AI-1 (out-of-sample, {tried} variants logged):")
    for c in gate_ai1(rerank, plain, mc, better_years(base), stable=stable, variants_tried=tried):
        typer.echo(
            f"  {'PASS' if c.passed else 'FAIL'} {c.name}: {c.value:.3f} (needs {c.required})"
        )


def _scorer_or_none(settings: Settings) -> FinbertScorer | None:
    try:
        return FinbertScorer(settings.finbert_model)
    except ConfigError as exc:
        typer.echo(f"Sentiment not scored: {exc}", err=True)
        return None


@ai_app.command("news")
def ai_news(
    symbol: Annotated[str, typer.Argument(help="NSE symbol, e.g. INFY.")],
    days: Annotated[int, typer.Option(min=1, max=365, help="Days of filings to show.")] = 30,
    fetch: Annotated[bool, typer.Option(help="Download the latest NSE filings first.")] = True,
) -> None:
    """One stock's latest filings with FinBERT mood (scored on the spot). Informs only."""
    settings, clock = get_settings(), SystemClock()
    sessions = make_session_factory(make_engine(settings.database_url))
    code = symbol.strip().upper()
    with ArchiveClient() as client:
        source = (
            NseAnnouncementSource(
                client, RawCache(settings.data_dir / "raw"), clock, refresh_after=NEWS_REFRESH
            )
            if fetch
            else None
        )
        result = symbol_news(
            code,
            market_date(clock.now()),
            SqlNewsRepository(sessions),
            source=source,
            scorer=_scorer_or_none(settings),
            days=days,
        )
    typer.echo(news_text(result, days))


@ai_app.command("check")
def ai_check(
    symbol: Annotated[str, typer.Argument(help="NSE symbol, e.g. INFY.")],
) -> None:
    """AI news check (Gemini, then Ollama) for any one stock, on today's filings. Informs only."""
    settings, clock = get_settings(), SystemClock()
    sessions = make_session_factory(make_engine(settings.database_url))
    analysts = build_analysts(settings)
    if not analysts:
        typer.echo("No analyst configured: set SWING_LLM_ORDER and a Gemini key.", err=True)
        raise typer.Exit(code=1)
    code, today = symbol.strip().upper(), market_date(clock.now())
    news = SqlNewsRepository(sessions)
    with ArchiveClient() as client:
        source = NseAnnouncementSource(
            client, RawCache(settings.data_dir / "raw"), clock, refresh_after=NEWS_REFRESH
        )
        symbol_news(code, today, news, source=source, scorer=_scorer_or_none(settings))
    prices, universe = SqlPriceRepository(sessions), SqlUniverseRepository(sessions)
    last = prices.latest_trade_date() or today
    ranks = momentum_ranks(prices, universe, last, DEFAULT_MOMENTUM)
    stores = NewsCheckStores(news, SqlEventRepository(sessions), SqlNewsCheckRepository(sessions))
    report = run_checks(inputs_for({code}, today, stores, ranks, live=True), stores, analysts)
    typer.echo(checks_text(today, report, title=f"AI news check for {code} on {today}"))


@ai_app.command("picks")
def ai_picks_cmd(
    make: Annotated[
        bool, typer.Option(help="Ask the AI for a new list from the latest close.")
    ] = False,
    score: Annotated[bool, typer.Option(help="Show the paper scorecard of all lists.")] = False,
) -> None:
    """AI pick list (ADR 0008): untested, tracked on paper. You check every pick yourself."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    prices = SqlPriceRepository(sessions)
    stores = PickStores(
        prices,
        SqlUniverseRepository(sessions),
        SqlIndexRepository(sessions),
        SqlNewsRepository(sessions),
        SqlEventRepository(sessions),
        SqlPickListRepository(sessions),
        SqlSurveillanceRepository(sessions),
    )
    if score:
        _echo_scorecard(pick_scorecard(stores, CostModel(), NIFTY_200))
        return
    if make:
        day = prices.latest_trade_date()
        pickers = build_pickers(settings)
        if day is None or not pickers:
            typer.echo(
                "Need price data and an AI model (SWING_LLM_ORDER, Ollama or a Gemini key).",
                err=True,
            )
            raise typer.Exit(code=1)
        picks = make_pick_list(day, stores, pickers, DEFAULT_MOMENTUM)
        if picks is None:
            typer.echo(
                "AI not run: no model answered (is Ollama open, or a Gemini key set?).", err=True
            )
            raise typer.Exit(code=1)
        typer.echo(pick_list_text(picks))
        return
    lists = stores.lists.all()
    if not lists:
        typer.echo("No AI pick list yet. Make one with `swing-edge ai picks --make`.")
        return
    typer.echo(pick_list_text(lists[-1]))


def _echo_scorecard(card: PickScorecard) -> None:
    if not card.periods:
        typer.echo("No AI pick lists to score yet.")
        return
    for p in card.periods:
        state = "open, marked at the last close" if p.is_open else f"sold {p.exit_day}"
        typer.echo(f"  {p.as_of} picks {', '.join(p.symbols)}: {p.ret:+.1%} ({state})")
    ai = card.equity.iloc[-1] - 1
    bench = card.benchmark.iloc[-1] - 1 if not card.benchmark.empty else float("nan")
    typer.echo(f"AI picks total {ai:+.1%} vs Nifty 200 {bench:+.1%} (after costs; untested).")
    for g in card.advice:
        typer.echo(
            f"  advice {g.label:14s}: {g.count} stocks, mean {g.mean_return:+.1%}, "
            f"worst {g.worst_return:+.1%} (before costs)"
        )


@ai_app.command("plan")
def ai_plan_cmd(
    make: Annotated[
        bool, typer.Option(help="Ask the AI for a full plan from the latest close.")
    ] = False,
    score: Annotated[bool, typer.Option(help="Show the paper scorecard of all plans.")] = False,
) -> None:
    """AI full plan (ADR 0009 C): untested; the AI sets weight, stop, hold within limits."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    prices = SqlPriceRepository(sessions)
    stores = PickStores(
        prices,
        SqlUniverseRepository(sessions),
        SqlIndexRepository(sessions),
        SqlNewsRepository(sessions),
        SqlEventRepository(sessions),
        SqlPickListRepository(sessions),
        SqlSurveillanceRepository(sessions),
    )
    plans = SqlPlanRepository(sessions)
    if score:
        _echo_plan_scorecard(plan_scorecard(stores, plans, CostModel(), NIFTY_200))
        return
    if make:
        day = prices.latest_trade_date()
        planners = build_planners(settings)
        if day is None or not planners:
            typer.echo("Need price data and an AI model (Ollama open, or a Gemini key).", err=True)
            raise typer.Exit(code=1)
        plan = make_plan(day, stores, plans, planners, DEFAULT_MOMENTUM)
        if plan is None:
            typer.echo("AI not run: no model answered within the limits.", err=True)
            raise typer.Exit(code=1)
        typer.echo(plan_text(plan))
        return
    saved = plans.all()
    if not saved:
        typer.echo("No AI full plan yet. Make one with `swing-edge ai plan --make`.")
        return
    typer.echo(plan_text(saved[-1]))


def _echo_plan_scorecard(card: PlanScorecard) -> None:
    if not card.trades:
        typer.echo("No AI full plans to score yet.")
        return
    for t in card.trades:
        typer.echo(
            f"  {t.symbol:12s} {t.weight:4.0%} bought {t.entry_day} -> {t.reason.value} "
            f"{t.exit_day}: {t.ret:+.1%}"
        )
    bench = "n/a" if card.benchmark_total is None else f"{card.benchmark_total:+.1%}"
    typer.echo(
        f"AI full plan total {card.total:+.1%} vs Nifty 200 {bench}; "
        f"{card.stopped} stop-outs (after costs; untested)."
    )


@ai_app.command("check-card")
def ai_check_card() -> None:
    """News check (shadow mode) on the latest rebalance card's buys; prints the verdicts."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    latest = SqlPaperRepository(sessions).latest_card()
    if latest is None:
        typer.echo("No card yet: make one with `swing-edge paper card --make`.", err=True)
        raise typer.Exit(code=1)
    analysts = build_analysts(settings)
    if not analysts:
        typer.echo("No analyst configured: set SWING_LLM_ORDER and a Gemini key.", err=True)
        raise typer.Exit(code=1)
    card = latest[0]
    stores = NewsCheckStores(
        SqlNewsRepository(sessions), SqlEventRepository(sessions), SqlNewsCheckRepository(sessions)
    )
    universe = SqlUniverseRepository(sessions)
    ranks = momentum_ranks(SqlPriceRepository(sessions), universe, card.as_of, DEFAULT_MOMENTUM)
    report = run_news_checks(card, stores, analysts, ranks)
    typer.echo(checks_text(card.as_of, report))


@data_app.command("fundamentals")
def fundamentals(
    symbol: Annotated[
        list[str] | None, typer.Option(help="Only these symbols (default: latest universe).")
    ] = None,
) -> None:
    """Save today's fundamentals snapshot (yfinance) for the universe. Run weekly."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    prices = SqlPriceRepository(sessions)
    latest = prices.latest_trade_date()
    symbols = symbol or (SqlUniverseRepository(sessions).members_on(latest) if latest else [])
    if not symbols:
        typer.echo("No symbols: build the universe first or pass --symbol.", err=True)
        raise typer.Exit(code=1)
    report = snapshot_fundamentals(
        yfinance_fundamentals.YFinanceFundamentalsSource(yfinance_fundamentals.fetch_yfinance_info),
        SqlFundamentalsRepository(sessions),
        symbols,
        market_date(SystemClock().now()),
    )
    typer.echo(
        f"{report.saved} snapshots saved, {len(report.empty)} empty, {len(report.failed)} failed."
    )


@signals_app.command("regime")
def regime(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[
        datetime | None, typer.Option(formats=[DATE_FMT], help="Last day (default: today).")
    ] = None,
) -> None:
    """Market regime per day (Gate 1); writes data/review/regime_history.csv."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    last = end.date() if end else market_date(SystemClock().now())
    history = regime_history(SqlIndexRepository(sessions), start.date(), last)
    out = settings.data_dir / "review" / "regime_history.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        f"{d.isoformat()},{'' if r is None else r.value}" for d, r in sorted(history.by_day.items())
    ]
    out.write_text("\n".join(["date,regime", *rows]) + "\n")
    latest = history.latest()
    now = (
        "no data" if latest is None else f"{latest[0]}: {latest[1].value if latest[1] else 'none'}"
    )
    typer.echo(f"Days per regime: {history.counts()}. Latest {now}. CSV: {out}")


@data_app.command("backfill-indices")
def backfill_indices_cmd(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[
        datetime | None, typer.Option(formats=[DATE_FMT], help="Last day (default: today).")
    ] = None,
) -> None:
    """Fill NIFTY 50 / INDIA VIX days missing from NSE files, from yfinance. Run after `load`."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    last = end.date() if end else market_date(SystemClock().now())
    report = backfill_indices(
        YFinanceIndexSource(),
        SqlIndexRepository(sessions),
        SqlPriceRepository(sessions),
        [NIFTY_50, INDIA_VIX],
        start=start.date(),
        end=last,
    )
    for name, count in report.filled.items():
        left = report.still_missing.get(name, ())
        typer.echo(f"{name}: filled {count}, still missing {len(left)} {list(map(str, left[:10]))}")
    if report.failed:
        typer.echo(f"Backup source failed for {list(report.failed)}.", err=True)
        raise typer.Exit(code=1)


@data_app.command("surveillance")
def surveillance() -> None:
    """Save today's ASM/GSM surveillance lists. Run daily (no history exists)."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    with ArchiveClient() as client:
        saved = snapshot_surveillance(
            NseSurveillanceSource(client),
            SqlSurveillanceRepository(sessions),
            market_date(SystemClock().now()),
        )
    typer.echo(f"{saved} surveillance entries saved.")


@backtest_app.command("run")
def backtest_run(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="Last day, YYYY-MM-DD.")],
    capital: Annotated[
        int, typer.Option(min=10_000, help="Starting capital in rupees.")
    ] = 1_000_000,
    setup: Annotated[SetupChoice, typer.Option(help="Setup to test.")] = SetupChoice.PULLBACK,
    entry: Annotated[EntryMode, typer.Option(help="open, or buy_stop (above the signal high).")] = (
        EntryMode.OPEN
    ),
) -> None:
    """Run the backtest for one setup. Results are trusted only after Gate A has passed."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    stores = Stores(
        SqlPriceRepository(sessions),
        SqlUniverseRepository(sessions),
        SqlIndexRepository(sessions),
        SqlEventRepository(sessions),
        SqlBanRepository(sessions),
    )
    data = prepare_backtest_data(stores, start.date(), end.date(), _setup_params(setup))
    result = run_backtest(data, BacktestConfig(capital=Decimal(capital), entry_mode=entry))
    review = settings.data_dir / "review"
    write_trades(review / "backtest_trades.csv", result.trades)
    write_equity(review / "backtest_equity.csv", result.equity)
    _echo_stats("ALL", result.stats())
    for label, stats in result.stats_by(lambda t: str(t.trade.entry_date.year)).items():
        _echo_stats(label, stats)
    for label, stats in result.stats_by(lambda t: t.regime.value).items():
        _echo_stats(label, stats)
    pauses = ", ".join(str(d) for d in result.pause_events) or "none"
    typer.echo(f"15% drawdown pause would have fired on: {pauses} (backtest kept trading)")
    mc = monte_carlo([float(t.trade.r_multiple or 0) for t in result.trades])
    typer.echo(
        f"Monte Carlo (1,000 reshuffles): 95th pct max drawdown {mc.drawdown_p95:.1%}, "
        f"losing streak {mc.losing_streak_p95}"
    )
    typer.echo("Gate B checks (in-sample; walk-forward still to come):")
    for check in gate_b(result.stats(), result.stats_by(lambda t: t.regime.value), mc):
        mark = "PASS" if check.passed else "FAIL"
        typer.echo(f"  {mark} {check.name}: {check.value:.3f} (needs {check.required})")
    top = sorted(result.rejections.items(), key=lambda kv: -kv[1])[:8]
    typer.echo(f"Rejections: {dict(top)}. CSVs in {review}")


def _echo_stats(label: str, s: PerformanceStats) -> None:
    typer.echo(
        f"{label:>8}: trades {s.trades:4d}  win {s.win_rate:5.1%}  exp {s.expectancy_r:+.2f}R  "
        f"PF {s.profit_factor:4.2f}  maxDD {s.max_drawdown:5.1%}"
    )


@data_app.command("symbols")
def symbols_cmd() -> None:
    """Store every symbol's ISIN from cached bhavcopy files (used to drop ETFs). No network."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    found = CachedBhavcopySymbols(settings.data_dir / "raw").symbols()
    saved = SqlSymbolRepository(sessions).upsert_symbols(found)
    non_equity = sum(1 for s in found if not is_equity_isin(s.isin))
    typer.echo(f"{saved} symbols saved, {non_equity} are not company shares (ETF/fund units).")


def _backtest_data(start: datetime, end: datetime, setup: SetupChoice) -> BacktestData:
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    stores = Stores(
        SqlPriceRepository(sessions),
        SqlUniverseRepository(sessions),
        SqlIndexRepository(sessions),
        SqlEventRepository(sessions),
        SqlBanRepository(sessions),
    )
    return prepare_backtest_data(stores, start.date(), end.date(), _setup_params(setup))


@backtest_app.command("walk-forward")
def backtest_walk_forward(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="Last day, YYYY-MM-DD.")],
    setup: Annotated[SetupChoice, typer.Option(help="Setup to test.")] = SetupChoice.PULLBACK,
    entry: Annotated[EntryMode, typer.Option(help="open, or buy_stop (above the signal high).")] = (
        EntryMode.OPEN
    ),
) -> None:
    """Walk-forward test (train 3 years, test 1, roll); prints out-of-sample Gate B checks."""
    data = _backtest_data(start, end, setup)
    variants = stability_variants(_setup_params(setup))
    result = walk_forward(data, BacktestConfig(entry_mode=entry), variants)
    for w in result.windows:
        typer.echo(
            f"train {w.train[0]}..{w.train[1]} -> {w.chosen:22s} | test {w.test[0].year}: "
            f"{w.test_stats.trades} trades, exp {w.test_stats.expectancy_r:+.2f}R"
        )
    _echo_stats("OOS", result.stats())
    oos_rs = [float(t.trade.r_multiple or 0) for t in result.test_trades]
    by_regime: dict[str, list[float]] = {}
    for t in result.test_trades:
        by_regime.setdefault(t.regime.value, []).append(float(t.trade.r_multiple or 0))
    regimes = {k: r_stats(v) for k, v in by_regime.items()}
    typer.echo(f"Variants tried: {result.variants_tried}. Gate B checks (out-of-sample):")
    for check in gate_b(result.stats(), regimes, monte_carlo(oos_rs), result.variants_tried):
        mark = "PASS" if check.passed else "FAIL"
        typer.echo(f"  {mark} {check.name}: {check.value:.3f} (needs {check.required})")


@backtest_app.command("stability")
def backtest_stability(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="Last day, YYYY-MM-DD.")],
    setup: Annotated[SetupChoice, typer.Option(help="Setup to test.")] = SetupChoice.PULLBACK,
) -> None:
    """Run each setting at -20% / +20%; results should hold (no sharp peak)."""
    data = _backtest_data(start, end, setup)
    variants = stability_variants(_setup_params(setup))
    for name, stats in stability(data, BacktestConfig(), variants).items():
        _echo_stats(name[:8], stats)
        typer.echo(f"          ({name})")


@backtest_app.command("study")
def backtest_study(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="Last day, YYYY-MM-DD.")],
    setup: Annotated[SetupChoice, typer.Option(help="Setup to test.")] = SetupChoice.PULLBACK,
) -> None:
    """Exit/stop study: 7 logged research variants (full period, in-sample)."""
    data = _backtest_data(start, end, setup)
    typer.echo(f"{'variant':20s} trades  win    exp(after)  exp(before)  PF    maxDD  stopped")
    for row in run_study(data, BacktestConfig()):
        s = row.stats
        typer.echo(
            f"{row.name:20s} {s.trades:5d}  {s.win_rate:5.1%}  {s.expectancy_r:+.3f}R    "
            f"{row.expectancy_before_costs:+.3f}R      {s.profit_factor:4.2f}  "
            f"{s.max_drawdown:5.1%}  {row.stop_rate:5.1%}"
        )


@app.command("daily")
def daily() -> None:
    """Evening data job: load, adjust, universe, events, surveillance, validate. Exit 1 on stop."""
    settings, clock = get_settings(), SystemClock()
    with job_lock(settings.data_dir / "daily.lock") as mine:
        if not mine:
            typer.echo("A daily run is already going: nothing to do.")
            return
        _daily(settings, clock)


def _daily(settings: Settings, clock: SystemClock) -> None:
    result, messages = run_daily(settings, clock)
    for step in result.steps:
        typer.echo(f"{step.status.upper():8s} {step.name:13s} {step.summary}")
    text = summary_text(result, market_date(clock.now()))
    try:  # back up even when a step failed: the data that exists is still worth keeping
        saved = backup_sqlite(
            settings.database_url, settings.data_dir / "backups", market_date(clock.now())
        )
        text += f"\nBackup: {saved.name}"
    except (ConfigError, OSError, sqlite3.Error) as exc:
        text += f"\nBackup FAILED: {exc}"
    typer.echo(text.splitlines()[-1])
    _notify(settings, text)
    for message in messages:  # paper fills and rebalance cards, one message each
        typer.echo(message)
        _notify(settings, message)
    if not result.ok:
        raise typer.Exit(code=1)


@app.command("morning")
def morning() -> None:
    """Morning order reminder (Phase 1.5): sent only when a rebalance card waits to be filled."""
    settings, clock = get_settings(), SystemClock()
    paper = SqlPaperRepository(make_session_factory(make_engine(settings.database_url)))
    text = morning_reminder(market_date(clock.now()), paper)
    if text is None:
        typer.echo("No pending card: nothing to send.")
        return
    typer.echo(text)
    _notify(settings, text)


@app.command("entry-check")
def entry_check_cmd() -> None:
    """9:20 AM: live Upstox prices of a waiting card's buys vs the 5% gap rule (warns only)."""
    settings, clock = get_settings(), SystemClock()
    sessions = make_session_factory(make_engine(settings.database_url))
    paper = SqlPaperRepository(sessions)
    with live_price_source(settings, sessions) as live:
        if live is None:
            typer.echo("No Upstox token (SWING_UPSTOX_ANALYTICS_TOKEN): entry check skipped.")
            return
        result = entry_check(market_date(clock.now()), paper, live)
    if result is None:
        typer.echo("No pending card: nothing to check.")
        return
    typer.echo(result.text)
    _notify(settings, result.text)


def _notify(settings: Settings, text: str) -> None:
    """Send to Telegram if configured; a failed alert is reported, never fatal."""
    token, chat = settings.telegram_bot_token, settings.telegram_chat_id
    if token is None or not chat or chat == "changeme" or token.get_secret_value() == "changeme":
        typer.echo("Telegram not configured (SWING_TELEGRAM_BOT_TOKEN / _CHAT_ID): alert skipped.")
        return
    try:
        TelegramNotifier(token.get_secret_value(), chat).send(text)
    except DataSourceError as exc:
        typer.echo(f"Telegram alert failed: {exc}", err=True)


@app.command("jobs")
def jobs(limit: Annotated[int, typer.Option(min=1, help="How many records.")] = 20) -> None:
    """Show the newest job-log records (system health)."""
    sessions = make_session_factory(make_engine(get_settings().database_url))
    for name, status, started in SqlJobLog(sessions, "daily").recent(limit):
        typer.echo(f"{started}  {status:8s} {name}")


def _benchmark(start: datetime, end: datetime, days: list[date]) -> pd.Series:
    sessions = make_session_factory(make_engine(get_settings().database_url))
    bars = SqlIndexRepository(sessions).get_bars("NIFTY 200", start.date(), end.date())
    closes = pd.Series({b.trade_date: b.close for b in bars}, dtype=float)
    return closes.reindex(days).ffill().dropna()


def _echo_portfolio(label: str, s: PortfolioStats) -> None:
    typer.echo(
        f"{label:>10}: CAGR {s.cagr:6.1%}  vol {s.volatility:5.1%}  Sharpe {s.sharpe:4.2f}  "
        f"maxDD {s.max_drawdown:5.1%}  profitable years {s.profitable_years}/{s.years}"
    )


@backtest_app.command("momentum")
def backtest_momentum(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="Last day, YYYY-MM-DD.")],
    walk_forward: Annotated[bool, typer.Option(help="Also run walk-forward + stability.")] = True,
) -> None:
    """v2 monthly momentum portfolio vs Nifty 200, with the v2 Gate B checks (ADR 0005)."""
    data = _backtest_data(start, end, SetupChoice.PULLBACK)
    config = MomentumConfig()
    result = run_momentum(data, config)
    bench = _benchmark(start, end, list(data.days))
    strat_stats, bench_stats = portfolio_stats(result.equity), portfolio_stats(bench)
    _echo_portfolio("momentum", strat_stats)
    _echo_portfolio("Nifty 200", bench_stats)
    years = yearly_returns(result.equity)
    b_years = yearly_returns(bench)
    for y, r in years.items():
        typer.echo(f"   {y}: {r:+6.1%}  (Nifty 200 {b_years.get(y, float('nan')):+6.1%})")
    typer.echo(
        f"Turnover {result.turnover_per_year():.1f}x/yr, costs paid Rs {result.costs_paid:,.0f}, "
        f"exits {len(result.exits)}, 15% brake would fire on {len(result.brake_events)} days"
    )
    mc = mc_drawdown(monthly_returns(result.equity))
    typer.echo("v2 Gate B (in-sample):")
    for c in gate_b_v2(strat_stats, bench_stats, mc, mc_drawdown(monthly_returns(bench))):
        typer.echo(
            f"  {'PASS' if c.passed else 'FAIL'} {c.name}: {c.value:.3f} (needs {c.required})"
        )
    if not walk_forward:
        return
    variants = momentum_variants()
    oos, windows = momentum_walk_forward(data, config, variants)
    for w in windows:
        span = f"{w.train[0]}..{w.train[1]}"
        typer.echo(f"  train {span} -> {w.chosen:14s} | {w.test_year}: {w.test_return:+6.1%}")
    oos_stats = portfolio_stats(oos)
    oos_bench = portfolio_stats(bench.loc[oos.index[0] :]) if not oos.empty else bench_stats
    _echo_portfolio("OOS", oos_stats)
    _echo_portfolio("Nifty OOS", oos_bench)
    typer.echo(f"v2 Gate B (out-of-sample, {len(variants)} variants):")
    bench_oos = bench.loc[oos.index[0] :] if not oos.empty else bench
    oos_mc, bench_mc = mc_drawdown(monthly_returns(oos)), mc_drawdown(monthly_returns(bench_oos))
    for c in gate_b_v2(oos_stats, oos_bench, oos_mc, bench_mc):
        typer.echo(
            f"  {'PASS' if c.passed else 'FAIL'} {c.name}: {c.value:.3f} (needs {c.required})"
        )
    typer.echo("Stability (full period):")
    for name, params in variants.items():
        s = portfolio_stats(run_on(data, MomentumConfig(params=params), data.days))
        typer.echo(
            f"  {name:14s} CAGR {s.cagr:6.1%}  Sharpe {s.sharpe:4.2f}  maxDD {s.max_drawdown:5.1%}"
        )


@data_app.command("flows")
def flows_cmd() -> None:
    """Save the latest FII/DII totals and today's bulk/block deals. Run daily (no history)."""
    sessions = make_session_factory(make_engine(get_settings().database_url))
    with ArchiveClient() as client:
        report = collect_flows(NseFlowSource(client), SqlFlowRepository(sessions))
    typer.echo(f"{report.fii_dii} FII/DII rows, {report.deals} deals saved.")


@backtest_app.command("momentum-dd")
def backtest_momentum_dd(
    start: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="First day, YYYY-MM-DD.")],
    end: Annotated[datetime, typer.Option(formats=[DATE_FMT], help="Last day, YYYY-MM-DD.")],
) -> None:
    """Drawdown control for momentum: base / brake / 8-month lookback / both, + walk-forward."""
    data = _backtest_data(start, end, SetupChoice.PULLBACK)
    bench = _benchmark(start, end, list(data.days))
    configs = drawdown_configs(MomentumConfig())
    for name, cfg in configs.items():
        result = run_momentum(data, cfg)
        _echo_portfolio(name[:10], portfolio_stats(result.equity))
        typer.echo(f"{'':12}MC 95% DD {mc_drawdown(monthly_returns(result.equity)):.1%}")
    oos, windows = config_walk_forward(data, configs)
    for w in windows:
        typer.echo(f"  {w.test_year}: {w.chosen:12s} {w.test_return:+6.1%}")
    oos_stats = portfolio_stats(oos)
    oos_bench = (
        portfolio_stats(bench.loc[oos.index[0] :]) if not oos.empty else portfolio_stats(bench)
    )
    _echo_portfolio("OOS", oos_stats)
    _echo_portfolio("Nifty OOS", oos_bench)
    typer.echo("v2 Gate B (out-of-sample; 10 momentum variants logged in total):")
    bench_oos = bench.loc[oos.index[0] :] if not oos.empty else bench
    oos_mc, bench_mc = mc_drawdown(monthly_returns(oos)), mc_drawdown(monthly_returns(bench_oos))
    for c in gate_b_v2(oos_stats, oos_bench, oos_mc, bench_mc):
        typer.echo(
            f"  {'PASS' if c.passed else 'FAIL'} {c.name}: {c.value:.3f} (needs {c.required})"
        )


@app.command("backup")
def backup() -> None:
    """Compressed copy of the database to data/backups/ (keeps the newest 7)."""
    settings = get_settings()
    saved = backup_sqlite(
        settings.database_url, settings.data_dir / "backups", market_date(SystemClock().now())
    )
    typer.echo(f"Backup written: {saved}")


@app.command("restore")
def restore(
    backup_file: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, help="A .db.gz backup.")
    ],
    target: Annotated[Path, typer.Argument(help="New database file to write (must not exist).")],
) -> None:
    """Unpack a compressed backup into a new database file; swap it in yourself."""
    try:
        restore_backup(backup_file, target)
    except ConfigError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Restored to {target}. Point SWING_DB_URL at it, or replace data/swing_edge.db.")


@paper_app.command("init")
def paper_init(
    capital: Annotated[int, typer.Option(min=10_000, help="Paper capital in rupees.")] = 1_000_000,
) -> None:
    """Open (or reset) the paper account. Positions are cleared."""
    sessions = make_session_factory(make_engine(get_settings().database_url))
    SqlPaperRepository(sessions).open_account(market_date(SystemClock().now()), Decimal(capital))
    typer.echo(f"Paper account opened with Rs {capital:,}. First card at the next month-end.")


@paper_app.command("status")
def paper_status_cmd() -> None:
    """Paper holdings, cash and equity at the latest close."""
    sessions = make_session_factory(make_engine(get_settings().database_url))
    status = paper_status(SqlPaperRepository(sessions), SqlPriceRepository(sessions))
    if status is None:
        typer.echo("No paper account or no price data. Run `swing-edge paper init`.")
        raise typer.Exit(code=1)
    typer.echo(
        f"{status.as_of}: equity Rs {status.equity:,.0f} ({status.return_pct:+.1%}), "
        f"cash Rs {status.cash:,.0f}, {len(status.positions)} positions"
    )
    for symbol, qty, last in status.positions:
        typer.echo(f"  {symbol:12s} x{qty:<6d} last {last}")


@paper_app.command("card")
def paper_card(
    make: Annotated[bool, typer.Option(help="Make a card now from the latest close.")] = False,
) -> None:
    """Show the latest rebalance card (or make one now with --make)."""
    sessions = make_session_factory(make_engine(get_settings().database_url))
    paper, prices = SqlPaperRepository(sessions), SqlPriceRepository(sessions)
    if make:
        day = prices.latest_trade_date()
        if day is None or paper.account() is None:
            typer.echo("Need price data and a paper account (swing-edge paper init).", err=True)
            raise typer.Exit(code=1)
        card = make_card(
            day,
            prices=prices,
            universe=SqlUniverseRepository(sessions),
            indices=SqlIndexRepository(sessions),
            paper=paper,
            params=DEFAULT_MOMENTUM,
            costs=CostModel(),
            surveillance=SqlSurveillanceRepository(sessions),
        )
        typer.echo(card.text())
        _echo_reasons(sessions, card)
        return
    latest = paper.latest_card()
    if latest is None:
        typer.echo("No card yet.")
        return
    card, status = latest
    typer.echo(f"[{status}]\n{card.text()}")
    _echo_reasons(sessions, card)


def _echo_reasons(sessions: sessionmaker[Session], card: RebalanceCard) -> None:
    stores = ExplainStores(
        SqlPriceRepository(sessions),
        SqlUniverseRepository(sessions),
        SqlNewsRepository(sessions),
        SqlEventRepository(sessions),
    )
    typer.echo(reasons_text(card, card_reasons(card, stores, DEFAULT_MOMENTUM)))


@journal_app.command("add")
def journal_add(  # noqa: PLR0917 - Typer maps CLI arguments to positional parameters
    fill_date: Annotated[datetime, typer.Argument(formats=[DATE_FMT], help="Fill date.")],
    symbol: Annotated[str, typer.Argument(help="NSE symbol.")],
    side: Annotated[str, typer.Argument(help="buy or sell.")],
    quantity: Annotated[int, typer.Argument(min=1)],
    price: Annotated[float, typer.Argument(min=0.01, help="Average fill price.")],
    card: Annotated[
        datetime | None, typer.Option(formats=[DATE_FMT], help="Card date this fill belongs to.")
    ] = None,
    note: Annotated[str, typer.Option(help="Free text, e.g. 'chased entry'.")] = "",
) -> None:
    """Log a fill you made in the broker app."""
    fill = Fill(
        fill_date.date(),
        symbol.strip().upper(),
        side.strip().lower(),
        quantity,
        Decimal(str(price)),
        card.date() if card else None,
        note,
    )
    sessions = make_session_factory(make_engine(get_settings().database_url))
    SqlJournalRepository(sessions).add_fill(fill)
    typer.echo(f"Logged {fill.side} {fill.symbol} x{fill.quantity} @ {fill.price}")


@journal_app.command("list")
def journal_list() -> None:
    """All logged fills."""
    sessions = make_session_factory(make_engine(get_settings().database_url))
    for f in SqlJournalRepository(sessions).fills():
        line = f"{f.fill_date} {f.side:4s} {f.symbol:12s} x{f.quantity:<6d} @ {f.price}"
        typer.echo(f"{line}  card {f.card_date}")


@paper_app.command("report")
def paper_report_cmd() -> None:
    """Gate C: paper vs backtest (same rules and days) vs Nifty 200, and real-fill slippage."""
    sessions = make_session_factory(make_engine(get_settings().database_url))
    paper = SqlPaperRepository(sessions)
    curve = paper.equity_curve()
    if len(curve) < MIN_MARKS:
        typer.echo("Not enough paper history yet (needs at least two daily marks).")
        raise typer.Exit(code=1)
    start, end = min(curve), max(curve)
    first = datetime(start.year, start.month, start.day, tzinfo=UTC)
    last = datetime(end.year, end.month, end.day, tzinfo=UTC)
    data = _backtest_data(first - timedelta(days=400), last, SetupChoice.PULLBACK)
    config = gate_c_backtest_config(paper)
    backtest = run_on(data, config, [d for d in data.days if d >= start])
    report = paper_report(
        paper, SqlJournalRepository(sessions), backtest, _benchmark(first, last, list(data.days))
    )
    if report is None:
        raise typer.Exit(code=1)
    span = f"{report.start}..{report.end} ({report.months:.1f} months)"
    typer.echo(
        f"{span}: paper {report.paper_return:+.2%}, backtest {report.backtest_return:+.2%}, "
        f"Nifty 200 {report.benchmark_return:+.2%}"
    )
    slip = "n/a" if report.slippage_bps is None else f"{report.slippage_bps:.1f} bps"
    typer.echo(f"Real fills matched to cards: {report.fills}, average slippage {slip}")
    typer.echo("Gate C checks:")
    for c in report.checks:
        typer.echo(
            f"  {'PASS' if c.passed else 'FAIL'} {c.name}: {c.value:.3f} (needs {c.required})"
        )


@app.command("api")
def api(port: Annotated[int, typer.Option(help="Port on 127.0.0.1.")] = 8000) -> None:
    """Start the read-only API on 127.0.0.1 only (docs at /docs)."""
    import uvicorn  # noqa: PLC0415 - server only needed for this command

    uvicorn.run(create_app(get_settings()), host="127.0.0.1", port=port, log_level="info")
