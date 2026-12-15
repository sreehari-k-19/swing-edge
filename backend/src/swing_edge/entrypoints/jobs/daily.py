"""Evening data job (spec: daily workflow, 4:30-5:30 PM): wires real sources into use cases.

Order: load recent NSE files -> symbols -> adjust -> universe -> events -> surveillance ->
validate -> paper fill -> month-end rebalance card -> flows -> weekly fundamentals.
The chain stops at the first failure or blocking check; every step is recorded in the job log.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.orm import Session, sessionmaker

from swing_edge.application.jobs import ChainResult, Step, StepOutcome, run_chain
from swing_edge.application.use_cases.adjust_prices import adjust_prices
from swing_edge.application.use_cases.ai_picks import PickStores, make_pick_list
from swing_edge.application.use_cases.ai_plans import make_plan
from swing_edge.application.use_cases.ai_vetoes import make_vetoes
from swing_edge.application.use_cases.alerts import AlertStores, evening_alerts, momentum_ranks
from swing_edge.application.use_cases.build_universe import build_universe
from swing_edge.application.use_cases.collect_flows import collect_flows
from swing_edge.application.use_cases.collect_news import collect_news, news_symbols
from swing_edge.application.use_cases.explain_card import (
    ExplainStores,
    card_reasons,
    reasons_text,
)
from swing_edge.application.use_cases.ingest_prices import (
    ingest_bans,
    ingest_bhavcopy,
    ingest_delivery,
    ingest_indices,
)
from swing_edge.application.use_cases.load_events import load_events
from swing_edge.application.use_cases.news_checks import (
    NewsCheckStores,
    checks_text,
    run_news_checks,
)
from swing_edge.application.use_cases.paper import fill_card, mark_equity, rebalance_due
from swing_edge.application.use_cases.score_news import score_news
from swing_edge.application.use_cases.snapshot_fundamentals import snapshot_fundamentals
from swing_edge.application.use_cases.snapshot_surveillance import snapshot_surveillance
from swing_edge.application.use_cases.validate_data import validate_day
from swing_edge.core.clock import Clock, market_date
from swing_edge.core.config import Settings
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.ai.picks import pick_list_text
from swing_edge.domain.ai.plan import plan_text
from swing_edge.domain.ai.veto import veto_list_text
from swing_edge.domain.portfolio.momentum import DEFAULT_MOMENTUM
from swing_edge.domain.risk.costs import CostModel
from swing_edge.entrypoints.jobs.analysts import (
    build_analysts,
    build_pickers,
    build_planners,
    build_vetoers,
)
from swing_edge.entrypoints.upstox_wiring import backup_close_source
from swing_edge.infrastructure.ai.finbert import FinbertScorer, ai_libraries_installed
from swing_edge.infrastructure.market_data import yfinance_fundamentals, yfinance_splits
from swing_edge.infrastructure.market_data.http import ArchiveClient
from swing_edge.infrastructure.market_data.manual_actions import (
    read_confirmed_gaps,
    read_manual_actions,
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
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlAlertLog,
    SqlBanRepository,
    SqlCorporateActionRepository,
    SqlDeliveryRepository,
    SqlEventRepository,
    SqlFlowRepository,
    SqlFundamentalsRepository,
    SqlIndexRepository,
    SqlJobLog,
    SqlNewsCheckRepository,
    SqlNewsRepository,
    SqlPaperRepository,
    SqlPickListRepository,
    SqlPlanRepository,
    SqlPriceRepository,
    SqlSurveillanceRepository,
    SqlSymbolRepository,
    SqlUniverseRepository,
    SqlVetoRepository,
)

log = get_logger(__name__)

LOOKBACK = timedelta(days=10)  # re-check recent days (late files, holidays)
UNIVERSE_LOOKBACK = timedelta(days=60)
ACTIONS_FROM = date(2015, 1, 1)
NEWS_LOOKBACK = timedelta(days=3)  # late filings arrive after the evening run
FUNDAMENTALS_EVERY = timedelta(days=7)  # weekly snapshot (ADR 0003)


def daily_chain(
    settings: Settings, clock: Clock, client: ArchiveClient, messages: list[str] | None = None
) -> list[Step]:
    """The evening steps, wired to real sources and the database."""
    sessions = make_session_factory(make_engine(settings.database_url))
    cache = RawCache(settings.data_dir / "raw")
    prices, universe = SqlPriceRepository(sessions), SqlUniverseRepository(sessions)
    indices = SqlIndexRepository(sessions)
    today = market_date(clock.now())
    first = (prices.latest_trade_date() or today) - LOOKBACK

    def load() -> StepOutcome:
        reports = [
            ingest_bhavcopy(NseBhavcopySource(client, cache, clock), prices, first, today),
            ingest_indices(NseIndexSource(client, cache, clock), indices, first, today),
            ingest_delivery(
                NseDeliverySource(client, cache, clock),
                SqlDeliveryRepository(sessions),
                first,
                today,
            ),
            ingest_bans(
                NseBanSource(client, cache, clock), SqlBanRepository(sessions), first, today
            ),
        ]
        failed = {r.dataset: len(r.failed) for r in reports if r.failed}
        loaded = {r.dataset: len(r.loaded) for r in reports}
        return StepOutcome(f"loaded {loaded}, failed {failed}", blocking="prices" in failed)

    def symbols() -> StepOutcome:
        found = CachedBhavcopySymbols(settings.data_dir / "raw").symbols()
        return StepOutcome(f"{SqlSymbolRepository(sessions).upsert_symbols(found)} symbols")

    def adjust() -> StepOutcome:
        exchange = NseCorporateActionSource(client, cache, clock)
        manual = read_manual_actions(settings.data_dir / "manual" / "corp_actions.csv")
        fallback = yfinance_splits.YFinanceSplitSource(
            settings.data_dir / "raw" / "yfinance_splits", clock
        )
        report = adjust_prices(
            prices,
            SqlCorporateActionRepository(sessions),
            manual + exchange.actions_between(ACTIONS_FROM, today),
            fallback,
        )
        confirmed = read_confirmed_gaps(settings.data_dir / "manual" / "confirmed_gaps.csv")
        write_suspects(
            settings.data_dir / "review" / "corp_action_suspects.csv", report.unexplained, confirmed
        )
        return StepOutcome(f"{report.actions} actions, {len(report.unexplained)} unclear gaps")

    def build() -> StepOutcome:
        report = build_universe(
            prices, universe, SqlSymbolRepository(sessions), today - UNIVERSE_LOOKBACK, today
        )
        return StepOutcome(f"median {report.median_members:.0f} stocks/day")

    def events() -> StepOutcome:
        corp = NseCorporateActionSource(client, cache, clock)
        source = NseEventSource(client, cache, clock, corp.raw_year)
        report = load_events(source, SqlEventRepository(sessions), today.year, today.year)
        return StepOutcome(f"{report.events} events this year")

    def surveillance() -> StepOutcome:
        saved = snapshot_surveillance(
            NseSurveillanceSource(client), SqlSurveillanceRepository(sessions), today
        )
        return StepOutcome(f"{saved} entries")

    def validate() -> StepOutcome:
        day = prices.latest_trade_date()
        if day is None:
            return StepOutcome("no price data", blocking=True)
        with backup_close_source(settings, sessions) as backup:
            report = validate_day(day, prices, universe, indices, backup, now=clock.now())
        return StepOutcome(f"{day}: {len(report.issues)} issues", blocking=report.blocking)

    def flows() -> StepOutcome:
        report = collect_flows(NseFlowSource(client), SqlFlowRepository(sessions))
        return StepOutcome(f"{report.fii_dii} FII/DII rows, {report.deals} deals")

    def fundamentals() -> StepOutcome:
        repo = SqlFundamentalsRepository(sessions)
        last = repo.latest_as_of()
        if last is not None and today - last < FUNDAMENTALS_EVERY:
            return StepOutcome(f"skipped: last snapshot {last}")
        day = prices.latest_trade_date()
        symbols = universe.members_on(day) if day else []
        source = yfinance_fundamentals.YFinanceFundamentalsSource(
            yfinance_fundamentals.fetch_yfinance_info
        )
        report = snapshot_fundamentals(source, repo, symbols, today)
        return StepOutcome(f"{report.saved} saved, {len(report.failed)} failed")

    paper = SqlPaperRepository(sessions)
    paper_fill, paper_mark, rebalance = paper_steps(
        prices, universe, indices, paper, messages, surveillance=SqlSurveillanceRepository(sessions)
    )
    stores = AlertStores(
        prices=prices,
        indices=indices,
        universe=universe,
        events=SqlEventRepository(sessions),
        bans=SqlBanRepository(sessions),
        surveillance=SqlSurveillanceRepository(sessions),
        paper=paper,
        log=SqlAlertLog(sessions),
    )

    return [
        Step("load", load),
        Step("symbols", symbols),
        Step("adjust", adjust),
        Step("universe", build),
        Step("events", events),
        Step("surveillance", surveillance),
        Step("validate", validate),
        paper_fill,
        rebalance,  # before the mark: a catch-up card is filled at once
        paper_mark,
        reasons_step(
            ExplainStores(prices, universe, SqlNewsRepository(sessions), stores.events),
            paper,
            messages,
        ),
        alerts_step(stores, messages),
        Step("flows", flows),  # optional collectors last: a failure skips no data step
        Step("fundamentals", fundamentals),
        *news_steps(  # last: a news outage skips nothing else
            NewsContext(settings, clock, client, cache, sessions, today),
            universe,
            paper,
            messages,
        ),
    ]


def paper_steps(
    prices: SqlPriceRepository,
    universe: SqlUniverseRepository,
    indices: SqlIndexRepository,
    paper: SqlPaperRepository,
    messages: list[str] | None,
    *,
    surveillance: SqlSurveillanceRepository | None = None,
) -> tuple[Step, Step, Step]:
    """Paper fill (T+1 open), equity mark, month-end card incl. a missed one (v2, Gate C)."""
    outbox = messages if messages is not None else []

    def paper_fill() -> StepOutcome:
        day = prices.latest_trade_date()
        if paper.account() is None or day is None:
            return StepOutcome("paper account not set up (swing-edge paper init)")
        report = fill_card(day, prices=prices, paper=paper, costs=CostModel())
        if report is None:
            return StepOutcome("no pending card")
        text = (
            f"Paper fill {report.filled_on} (card {report.card_date}): "
            f"{report.sold} sold, {report.bought} bought, skipped {list(report.skipped)}"
        )
        outbox.append(text)
        return StepOutcome(text)

    def rebalance() -> StepOutcome:
        day = prices.latest_trade_date()
        if paper.account() is None or day is None:
            return StepOutcome("paper account not set up (swing-edge paper init)")
        due = rebalance_due(
            day,
            prices=prices,
            universe=universe,
            indices=indices,
            paper=paper,
            params=DEFAULT_MOMENTUM,
            costs=CostModel(),
            surveillance=surveillance,
        )
        if due is None:
            return StepOutcome(f"{day}: no month-end card due")
        outbox.append(due.text)
        card = due.card
        note = " (catch-up)" if due.caught_up else ""
        return StepOutcome(
            f"card {card.as_of}{note}: {len(card.sells)} sells, {len(card.buys)} buys"
        )

    def mark() -> StepOutcome:
        status = mark_equity(paper, prices)
        if status is None:
            return StepOutcome("paper account not set up")
        return StepOutcome(f"paper equity Rs {status.equity:,.0f} ({status.return_pct:+.1%})")

    return Step("paper_fill", paper_fill), Step("paper_mark", mark), Step("rebalance", rebalance)


def run_daily(settings: Settings, clock: Clock) -> tuple[ChainResult, list[str]]:
    """Run the chain; also return extra messages (paper fills, rebalance cards) to send."""
    sessions = make_session_factory(make_engine(settings.database_url))
    messages: list[str] = []
    with ArchiveClient() as client:
        steps = daily_chain(settings, clock, client, messages)
        return run_chain(steps, SqlJobLog(sessions, "daily"), clock), messages


def alerts_step(stores: AlertStores, messages: list[str] | None) -> Step:
    """Evening alerts (Phase 1.5): one digest, plus each urgent alert on its own."""
    outbox = messages if messages is not None else []

    def alerts() -> StepOutcome:
        day = stores.prices.latest_trade_date()
        if day is None:
            return StepOutcome("no price data")
        result = evening_alerts(day, stores, DEFAULT_MOMENTUM)
        if result.sent:
            outbox.append(result.digest)
            outbox.extend(result.urgent)
        return StepOutcome(f"{len(result.sent)} sent, {len(result.urgent)} urgent")

    return Step("alerts", alerts)


@dataclass(frozen=True, slots=True)
class NewsContext:
    settings: Settings
    clock: Clock
    client: ArchiveClient
    cache: RawCache
    sessions: sessionmaker[Session]
    today: date


def news_steps(
    ctx: NewsContext,
    universe: SqlUniverseRepository,
    paper: SqlPaperRepository,
    messages: list[str] | None,
) -> tuple[Step, ...]:
    """Phase 2: filings, FinBERT, news check, AI pick list (ADR 0008), AI full plan (0009)."""
    repo = SqlNewsRepository(ctx.sessions)
    outbox = messages if messages is not None else []

    def news() -> StepOutcome:
        keep = news_symbols(universe, paper, ctx.today - UNIVERSE_LOOKBACK, ctx.today)
        source = NseAnnouncementSource(ctx.client, ctx.cache, ctx.clock)
        report = collect_news(source, repo, keep, ctx.today - NEWS_LOOKBACK, ctx.today)
        if not report.ok:
            raise DataSourceError(f"news windows failed: {list(report.failed)}")
        return StepOutcome(f"{report.added} new filings ({report.fetched} seen)")

    def sentiment() -> StepOutcome:
        if not ai_libraries_installed():
            log.warning("sentiment_skipped", reason="AI libraries not installed")
            return StepOutcome("not run: AI libraries not installed (make setup-ai)")
        report = score_news(repo, FinbertScorer(ctx.settings.finbert_model))
        return StepOutcome(f"{report.scored} filings scored")

    def news_check() -> StepOutcome:
        latest = paper.latest_card()
        prices = SqlPriceRepository(ctx.sessions)
        if latest is None or latest[0].as_of != prices.latest_trade_date():
            return StepOutcome("no new card today")
        card = latest[0]
        analysts = build_analysts(ctx.settings)
        if not analysts:
            return StepOutcome("not run: no analyst configured (SWING_LLM_ORDER)")
        stores = NewsCheckStores(
            repo, SqlEventRepository(ctx.sessions), SqlNewsCheckRepository(ctx.sessions)
        )
        ranks = momentum_ranks(prices, universe, card.as_of, DEFAULT_MOMENTUM)
        report = run_news_checks(card, stores, analysts, ranks)
        outbox.append(checks_text(card.as_of, report))
        return StepOutcome(
            f"{len(report.checks)} checked ({report.asked} asked), {len(report.failed)} not run"
        )

    def ai_picks() -> StepOutcome:
        latest = paper.latest_card()
        prices = SqlPriceRepository(ctx.sessions)
        if latest is None or latest[0].as_of != prices.latest_trade_date():
            return StepOutcome("no new card today")
        pickers = build_pickers(ctx.settings)
        if not pickers:
            return StepOutcome("not run: no analyst configured (SWING_LLM_ORDER)")
        stores = PickStores(
            prices, universe, SqlIndexRepository(ctx.sessions), repo,
            SqlEventRepository(ctx.sessions), SqlPickListRepository(ctx.sessions),
            SqlSurveillanceRepository(ctx.sessions),
        )  # fmt: skip
        picks = make_pick_list(latest[0].as_of, stores, pickers, DEFAULT_MOMENTUM)
        if picks is None:
            outbox.append(f"AI picks for {latest[0].as_of}: AI not run (no model answered).")
            return StepOutcome("AI not run")
        outbox.append(pick_list_text(picks))
        return StepOutcome(f"{len(picks.picks)} picks ({picks.model})")

    def ai_plan() -> StepOutcome:
        latest = paper.latest_card()
        prices = SqlPriceRepository(ctx.sessions)
        if latest is None or latest[0].as_of != prices.latest_trade_date():
            return StepOutcome("no new card today")
        planners = build_planners(ctx.settings)
        if not planners:
            return StepOutcome("not run: no analyst configured (SWING_LLM_ORDER)")
        stores = PickStores(
            prices, universe, SqlIndexRepository(ctx.sessions), repo,
            SqlEventRepository(ctx.sessions), SqlPickListRepository(ctx.sessions),
            SqlSurveillanceRepository(ctx.sessions),
        )  # fmt: skip
        plan = make_plan(
            latest[0].as_of, stores, SqlPlanRepository(ctx.sessions), planners, DEFAULT_MOMENTUM
        )
        if plan is None:
            outbox.append(f"AI full plan for {latest[0].as_of}: AI not run (no model answered).")
            return StepOutcome("AI not run")
        outbox.append(plan_text(plan))
        return StepOutcome(f"{len(plan.buys)} buys, {plan.cash:.0%} cash ({plan.model})")

    return (
        Step("news", news),
        Step("sentiment", sentiment),
        Step("news_check", news_check),
        Step("ai_picks", ai_picks),
        Step("ai_plan", ai_plan),
        veto_step(ctx, universe, paper, repo, outbox),
    )


def veto_step(
    ctx: NewsContext,
    universe: SqlUniverseRepository,
    paper: SqlPaperRepository,
    news_repo: SqlNewsRepository,
    outbox: list[str],
) -> Step:
    """AI veto of today's v2 card (ADR 0013): remove-only, paper lane, untested."""

    def ai_veto() -> StepOutcome:
        latest = paper.latest_card()
        prices = SqlPriceRepository(ctx.sessions)
        if latest is None or latest[0].as_of != prices.latest_trade_date():
            return StepOutcome("no new card today")
        vetoers = build_vetoers(ctx.settings)
        if not vetoers:
            return StepOutcome("not run: no analyst configured (SWING_LLM_ORDER)")
        stores = PickStores(
            prices, universe, SqlIndexRepository(ctx.sessions), news_repo,
            SqlEventRepository(ctx.sessions), SqlPickListRepository(ctx.sessions),
            SqlSurveillanceRepository(ctx.sessions),
        )  # fmt: skip
        result = make_vetoes(
            latest[0], stores, SqlVetoRepository(ctx.sessions), vetoers, DEFAULT_MOMENTUM
        )
        if result is None:
            outbox.append(f"AI veto for {latest[0].as_of}: AI not run (no model answered).")
            return StepOutcome("AI not run")
        outbox.append(veto_list_text(result))
        return StepOutcome(f"{len(result.vetoes)} skipped ({result.model})")

    return Step("ai_veto", ai_veto)


def reasons_step(
    stores: ExplainStores, paper: SqlPaperRepository, messages: list[str] | None
) -> Step:
    """Phase 2 step 7: plain reasons for a card made today (computed facts only)."""
    outbox = messages if messages is not None else []

    def card_reasons_run() -> StepOutcome:
        latest = paper.latest_card()
        if latest is None or latest[0].as_of != stores.prices.latest_trade_date():
            return StepOutcome("no new card today")
        reasons = card_reasons(latest[0], stores, DEFAULT_MOMENTUM)
        outbox.append(reasons_text(latest[0], reasons))
        return StepOutcome(f"{len(reasons)} lines explained")

    return Step("card_reasons", card_reasons_run)
