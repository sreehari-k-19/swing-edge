"""Evening data job (spec: daily workflow, 4:30-5:30 PM): wires real sources into use cases.

Order: load recent NSE files -> symbols -> adjust -> universe -> events -> surveillance ->
validate -> flows (FII/DII, bulk/block deals) -> weekly fundamentals. The chain stops at
the first failure or blocking check; every step is recorded in the job log.
"""

from datetime import date, timedelta

from swing_edge.application.jobs import ChainResult, Step, StepOutcome, run_chain
from swing_edge.application.use_cases.adjust_prices import adjust_prices
from swing_edge.application.use_cases.build_universe import build_universe
from swing_edge.application.use_cases.collect_flows import collect_flows
from swing_edge.application.use_cases.ingest_prices import (
    ingest_bans,
    ingest_bhavcopy,
    ingest_delivery,
    ingest_indices,
)
from swing_edge.application.use_cases.load_events import load_events
from swing_edge.application.use_cases.snapshot_fundamentals import snapshot_fundamentals
from swing_edge.application.use_cases.snapshot_surveillance import snapshot_surveillance
from swing_edge.application.use_cases.validate_data import validate_day
from swing_edge.core.clock import Clock, market_date
from swing_edge.core.config import Settings
from swing_edge.infrastructure.market_data import yfinance_fundamentals, yfinance_splits
from swing_edge.infrastructure.market_data.http import ArchiveClient
from swing_edge.infrastructure.market_data.manual_actions import (
    read_manual_actions,
    write_suspects,
)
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
from swing_edge.infrastructure.market_data.yfinance_closes import YFinanceCloseSource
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
    SqlPriceRepository,
    SqlSurveillanceRepository,
    SqlSymbolRepository,
    SqlUniverseRepository,
)

LOOKBACK = timedelta(days=10)  # re-check recent days (late files, holidays)
UNIVERSE_LOOKBACK = timedelta(days=60)
ACTIONS_FROM = date(2015, 1, 1)
FUNDAMENTALS_EVERY = timedelta(days=7)  # weekly snapshot (ADR 0003)


def daily_chain(settings: Settings, clock: Clock, client: ArchiveClient) -> list[Step]:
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
        write_suspects(
            settings.data_dir / "review" / "corp_action_suspects.csv", report.unexplained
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
        report = validate_day(
            day, prices, universe, indices, YFinanceCloseSource(), now=clock.now()
        )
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

    return [
        Step("load", load),
        Step("symbols", symbols),
        Step("adjust", adjust),
        Step("universe", build),
        Step("events", events),
        Step("surveillance", surveillance),
        Step("validate", validate),
        Step("flows", flows),  # optional collectors last: a failure skips no data step
        Step("fundamentals", fundamentals),
    ]


def run_daily(settings: Settings, clock: Clock) -> ChainResult:
    sessions = make_session_factory(make_engine(settings.database_url))
    with ArchiveClient() as client:
        return run_chain(daily_chain(settings, clock, client), SqlJobLog(sessions, "daily"), clock)
