"""`swing-edge` command line. Commands parse input, call one function, report the result."""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated

import typer

from swing_edge.application.use_cases.adjust_prices import adjust_prices
from swing_edge.application.use_cases.ingest_prices import (
    IngestReport,
    ingest_bhavcopy,
    ingest_delivery,
    ingest_indices,
)
from swing_edge.core.clock import SystemClock, market_date
from swing_edge.core.config import get_settings
from swing_edge.core.log import configure_logging, get_logger
from swing_edge.infrastructure.market_data import yfinance_splits
from swing_edge.infrastructure.market_data.http import ArchiveClient
from swing_edge.infrastructure.market_data.manual_actions import (
    read_manual_actions,
    write_manual_template,
    write_suspects,
)
from swing_edge.infrastructure.market_data.nse_bhavcopy import NseBhavcopySource
from swing_edge.infrastructure.market_data.nse_corp_actions import NseCorporateActionSource
from swing_edge.infrastructure.market_data.nse_delivery import NseDeliverySource
from swing_edge.infrastructure.market_data.nse_indices import NseIndexSource
from swing_edge.infrastructure.market_data.raw_cache import RawCache
from swing_edge.infrastructure.persistence import migrations
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlCorporateActionRepository,
    SqlDeliveryRepository,
    SqlIndexRepository,
    SqlPriceRepository,
)

app = typer.Typer(help="Swing Edge command line.", no_args_is_help=True)
db_app = typer.Typer(help="Database commands.", no_args_is_help=True)
data_app = typer.Typer(help="Market data commands.", no_args_is_help=True)
app.add_typer(db_app, name="db")
app.add_typer(data_app, name="data")

DATE_FMT = "%Y-%m-%d"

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


class Dataset(StrEnum):
    ALL = "all"
    PRICES = "prices"
    INDICES = "indices"
    DELIVERY = "delivery"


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
    write_suspects(review_csv, report.unexplained)
    typer.echo(
        f"{report.symbols} symbols, {report.actions} actions applied, "
        f"{len(report.unexplained)} gaps to review in {review_csv}, "
        f"{len(report.source_failures)} source failures."
    )
