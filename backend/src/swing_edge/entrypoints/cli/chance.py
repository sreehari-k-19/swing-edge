"""`swing-edge chance ...`: v3 "trade on chance" research (ADR 0011). Wiring and output."""

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer

from swing_edge.application.backtest.chance import ChanceConfig
from swing_edge.application.backtest.chance_data import (
    chance_data_for,
    leader_scores,
    ranked_triggers,
)
from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.prepare import Stores, prepare_backtest_data
from swing_edge.application.use_cases.buy_time import (
    MINUTES_FROM,
    MinuteBook,
    compare_buy_times,
    live_result,
    live_signals,
)
from swing_edge.application.use_cases.buy_time import (
    report_markdown as buy_time_markdown,
)
from swing_edge.application.use_cases.chance_lab import (
    ChanceRequest,
    report_markdown,
    run_chance_trial,
)
from swing_edge.application.use_cases.chance_paper import ChanceBook, chance_book
from swing_edge.core.clock import SystemClock, market_date
from swing_edge.core.config import get_settings
from swing_edge.core.errors import InvalidModelError, TrialBudgetError
from swing_edge.domain.chance.spec import (
    ChanceSpec,
    Trigger,
    baseline_spec,
    spec_from_dict,
    spec_hash,
    spec_to_dict,
)
from swing_edge.domain.lab.trials import TrialSource
from swing_edge.domain.market.models import NIFTY_200
from swing_edge.infrastructure.market_data.raw_cache import RawCache
from swing_edge.infrastructure.market_data.upstox import upstox_client
from swing_edge.infrastructure.market_data.upstox_minutes import UpstoxMinuteSource
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.lab_trials import CsvTrialLog
from swing_edge.infrastructure.persistence.repositories import (
    SqlBanRepository,
    SqlChancePaperRepository,
    SqlEventRepository,
    SqlFundamentalsRepository,
    SqlIndexRepository,
    SqlPriceRepository,
    SqlSurveillanceRepository,
    SqlSymbolRepository,
    SqlUniverseRepository,
)

chance_app = typer.Typer(
    help='v3 "trade on chance" research (ADR 0011). No live trades.', no_args_is_help=True
)
DEFAULT_START = "2016-01-01"


def _trial_log() -> CsvTrialLog:
    return CsvTrialLog(get_settings().data_dir / "review" / "lab_trials.csv")


@chance_app.command("example")
def chance_example() -> None:
    """Print the baseline spec to copy and edit (then: swing-edge chance run FILE)."""
    typer.echo(json.dumps(spec_to_dict(baseline_spec()), indent=2))


@chance_app.command("run")
def chance_run(
    spec_file: Annotated[
        Path | None, typer.Argument(help="Spec JSON file (default: the baseline).")
    ] = None,
    start: Annotated[str, typer.Option(help="First day, YYYY-MM-DD.")] = DEFAULT_START,
    end: Annotated[str | None, typer.Option(help="Last day (default: latest data).")] = None,
) -> None:
    """Walk-forward one v3 spec vs momentum v2, print the Gate v3 table, log the trial."""
    try:
        spec = spec_from_dict(json.loads(spec_file.read_text())) if spec_file else baseline_spec()
    except (InvalidModelError, json.JSONDecodeError, OSError) as exc:
        typer.echo(f"Bad spec file: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _run(spec, start, end)


@chance_app.command("buy-time")
def chance_buy_time(
    end: Annotated[str | None, typer.Option(help="Last day (default: latest data).")] = None,
) -> None:
    """S5: compare buy times on Upstox minute bars (2022 onward), baseline rules. Read-only."""
    settings = get_settings()
    token = settings.upstox_analytics_token
    if token is None:
        typer.echo("Set SWING_UPSTOX_ANALYTICS_TOKEN in .env first.", err=True)
        raise typer.Exit(code=1)
    sessions = make_session_factory(make_engine(settings.database_url))
    prices, indices = SqlPriceRepository(sessions), SqlIndexRepository(sessions)
    last = date.fromisoformat(end) if end else prices.latest_trade_date()
    if last is None:
        typer.echo("No price data.", err=True)
        raise typer.Exit(code=1)
    stores = Stores(
        prices,
        SqlUniverseRepository(sessions),
        indices,
        SqlEventRepository(sessions),
        SqlBanRepository(sessions),
    )
    typer.echo(f"Loading {MINUTES_FROM} to {last}; first run also downloads minute bars...")
    data = prepare_backtest_data(stores, MINUTES_FROM, last)
    source = UpstoxMinuteSource(
        upstox_client(token.get_secret_value()),
        SqlSymbolRepository(sessions).isins(),
        RawCache(settings.data_dir / "raw"),
        today=market_date(SystemClock().now()),
    )
    text = _buy_time_report(data, SqlFundamentalsRepository(sessions).sectors(), source)
    typer.echo(text)
    folder = settings.data_dir / "lab" / "chance"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"buy-time-{datetime.now(UTC):%Y%m%d-%H%M%S}.md"
    path.write_text(text)
    typer.echo(f"Saved: {path}")


def _buy_time_report(
    data: BacktestData, sectors: dict[str, str], source: UpstoxMinuteSource
) -> str:
    spec = baseline_spec()
    scores = leader_scores(data)
    config = ChanceConfig(rule=spec.exit_rule())
    daily = chance_data_for(data, spec, scores, sectors)
    book = MinuteBook(source, daily)
    morning = compare_buy_times(daily, config, book)
    only = replace(spec, triggers=(Trigger.BREAKOUT,))
    closing = chance_data_for(data, only, scores, sectors)
    leaders = ranked_triggers(scores, scores.notna(), only.top_k)
    live = live_signals(closing, leaders, only, book)
    breakout = [compare_buy_times(closing, config, book)[0], live_result(live, config)]
    breakout[0] = replace(breakout[0], name="wait for close, buy 9:15")
    return buy_time_markdown(
        morning, breakout, first=data.days[0], last=data.days[-1], missing=len(book.missing)
    )


def _run(spec: ChanceSpec, start: str, end: str | None) -> None:
    sessions = make_session_factory(make_engine(get_settings().database_url))
    prices, indices = SqlPriceRepository(sessions), SqlIndexRepository(sessions)
    first = date.fromisoformat(start)
    last = date.fromisoformat(end) if end else prices.latest_trade_date()
    if last is None:
        typer.echo("No price data.", err=True)
        raise typer.Exit(code=1)
    stores = Stores(
        prices,
        SqlUniverseRepository(sessions),
        indices,
        SqlEventRepository(sessions),
        SqlBanRepository(sessions),
    )
    typer.echo(f"Loading {first} to {last} (a few minutes on the full history)...")
    data = prepare_backtest_data(stores, first, last)
    now = SystemClock().now()
    try:
        report = run_chance_trial(
            ChanceRequest(spec, TrialSource.MANUAL, "v3", market_date(now), datetime.now(UTC)),
            data,
            SqlFundamentalsRepository(sessions).sectors(),
            _benchmark(indices, data, first, last),
            _trial_log(),
        )
    except (TrialBudgetError, InvalidModelError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    text = report_markdown(report)
    typer.echo(text)
    typer.echo(f"Saved: {_save(spec, report.key, text)}")


def _save(spec: ChanceSpec, key: str, report: str) -> Path:
    lab = get_settings().data_dir / "lab" / "chance"
    lab.mkdir(parents=True, exist_ok=True)
    (lab / f"{spec_hash(spec)}.json").write_text(json.dumps(spec_to_dict(spec), indent=2))
    path = lab / f"{key}-{datetime.now(UTC):%Y%m%d-%H%M%S}.md"
    path.write_text(report)
    return path


def _benchmark(
    indices: SqlIndexRepository, data: BacktestData, start: date, end: date
) -> pd.Series:
    bars = indices.get_bars(NIFTY_200, start, end)
    series = pd.Series({b.trade_date: b.close for b in bars}, dtype=float)
    return series.reindex(list(data.days)).ffill().dropna()


MIN_V3_CAPITAL = 10_000
NOT_PROVEN = "v3 FAILED its backtest gate (docs/adr/0011). Paper research only; no real money."


@chance_app.command("paper-init")
def chance_paper_init(
    capital: Annotated[
        int, typer.Option(min=MIN_V3_CAPITAL, help="Paper capital in rupees.")
    ] = 1_000_000,
) -> None:
    """Open (or reset) the v3 paper account, separate from v2. Clears the Start/Stop log."""
    sessions = make_session_factory(make_engine(get_settings().database_url))
    day = market_date(SystemClock().now())
    SqlChancePaperRepository(sessions).open_account(day, Decimal(capital))
    typer.echo(f"v3 paper account opened with Rs {capital:,} on {day}. {NOT_PROVEN}")
    if capital < 500_000:  # noqa: PLR2004 - the S2 finding: small accounts take no v3 trades
        typer.echo(
            "Warning: under about Rs 5 lakh the spec risk rules round most v3 buys to zero "
            "shares or fail the cost rule, so the lane may take no trades."
        )


@chance_app.command("paper")
def chance_paper() -> None:
    """The v3 paper book: card for the next open, holdings, closed trades (suggestions only)."""
    sessions = make_session_factory(make_engine(get_settings().database_url))
    stores = Stores(
        SqlPriceRepository(sessions),
        SqlUniverseRepository(sessions),
        SqlIndexRepository(sessions),
        SqlEventRepository(sessions),
        SqlBanRepository(sessions),
    )
    book = chance_book(
        SqlChancePaperRepository(sessions),
        stores,
        SqlFundamentalsRepository(sessions).sectors(),
        SqlSurveillanceRepository(sessions),
    )
    if book is None:
        typer.echo("No v3 paper account or no price data. Run `swing-edge chance paper-init`.")
        raise typer.Exit(code=1)
    typer.echo(_book_text(book))


def _book_text(book: ChanceBook) -> str:
    state = "ON" if book.enabled else "OFF (new buys blocked; exits still run)"
    if book.days == 0:
        return (
            f"v3 paper account open with Rs {book.capital:,.0f}. No price data since the start "
            f"yet: run `swing-edge daily` after a market close. Switch {state}.\n{NOT_PROVEN}"
        )
    lines = [
        f"v3 paper at the {book.as_of} close: equity Rs {book.equity:,.0f} "
        f"({book.return_pct:+.1%}), cash Rs {book.cash:,.0f}. Switch {state}.",
        NOT_PROVEN,
    ]
    lines += [
        f"  HOLD {h.symbol} x{h.quantity} bought {h.entry_date} at {h.entry_price}; "
        f"stop {h.stop}, goal {h.target}, day {h.days_held}"
        for h in book.holdings
    ]
    lines += [
        f"  BUY next open {o.symbol} x{o.quantity} (signal close {o.ref_price}, a suggestion)"
        for o in book.pending
    ]
    lines += [
        f"  DONE {t.symbol} {t.entry_date}->{t.exit_date} {t.exit_kind.value}: "
        f"Rs {t.pnl:,.0f} ({t.r_multiple:+.2f}R)"
        for t in book.trades[-10:]
    ]
    if not (book.holdings or book.pending or book.trades):
        lines.append("  Nothing yet: no signal passed the risk rules.")
    return "\n".join(lines)


@chance_app.command("switch")
def chance_switch(
    state: Annotated[str, typer.Argument(help="on = allow new v3 buys, off = block them.")],
) -> None:
    """Start or stop new v3 buys. Exits always run. Logged by day for a fair comparison."""
    if state not in ("on", "off"):
        typer.echo("Say `on` or `off`.", err=True)
        raise typer.Exit(code=1)
    repo = SqlChancePaperRepository(make_session_factory(make_engine(get_settings().database_url)))
    if repo.account() is None:
        typer.echo("No v3 paper account. Run `swing-edge chance paper-init`.", err=True)
        raise typer.Exit(code=1)
    day = market_date(SystemClock().now())
    repo.set_enabled(day, state == "on")
    typer.echo(f"v3 new buys {state.upper()} from {day}.")
