"""`swing-edge v21`: the v1 vs v2.1 study (docs/v2.1-test-plan.md). Wiring and output."""

from collections import defaultdict
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import typer

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.backtest.lab_data import lab_inputs_from
from swing_edge.application.backtest.momentum import MomentumConfig
from swing_edge.application.backtest.prepare import WARM_UP, Stores, prepare_backtest_data
from swing_edge.application.backtest.v21_study import (
    CAPITAL,
    REPORT_FROM,
    SLIPPAGES,
    SMALL_CAPITAL,
    Numbers,
    StudyInputs,
    equal_weight_top,
    go_no_go,
    grid,
    numbers,
    run,
    v1_config,
    v21_steps,
    with_slippage,
)
from swing_edge.core.config import get_settings
from swing_edge.domain.lab.score import guard_days
from swing_edge.domain.lab.spec import MarketGuard
from swing_edge.domain.market.adjustment import ActionKind
from swing_edge.domain.market.dividends import dividend_rupees
from swing_edge.domain.market.events import EventKind
from swing_edge.domain.market.models import INDIA_VIX
from swing_edge.domain.portfolio.total_return import total_return_index
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlBanRepository,
    SqlCorporateActionRepository,
    SqlEventRepository,
    SqlFundamentalsRepository,
    SqlIndexRepository,
    SqlPriceRepository,
    SqlUniverseRepository,
)
from swing_edge.infrastructure.reports import index_yields

START = date(2016, 1, 1)
MAX_YIELD = 0.25  # a bigger "dividend" is a parsing or data fault: skip it
FINAL = "+ VIX jump guard (= v2.1)"


def _load() -> tuple[StudyInputs, dict[str, pd.Series], Path]:
    """Data, dividends, VIX guard days and benchmarks for the studies."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    prices, indices = SqlPriceRepository(sessions), SqlIndexRepository(sessions)
    events = SqlEventRepository(sessions)
    last = prices.latest_trade_date()
    if last is None:
        typer.echo("No price data.", err=True)
        raise typer.Exit(code=1)
    stores = Stores(
        prices, SqlUniverseRepository(sessions), indices, events, SqlBanRepository(sessions)
    )
    typer.echo(f"Loading {START} to {last}...")
    data = prepare_backtest_data(stores, START, last)
    vix = pd.Series(
        {b.trade_date: b.close for b in indices.get_bars(INDIA_VIX, START - WARM_UP, last)}
    )
    dividends = _dividends(data, prices, events, SqlCorporateActionRepository(sessions))
    inputs = StudyInputs(
        data,
        SqlFundamentalsRepository(sessions).sectors(),
        dividends,
        guard_days(MarketGuard.VIX_RISING, lab_inputs_from(data, vix=vix)),
    )
    benchmarks = _benchmarks(data, dividends, settings.data_dir / "raw" / "indices")
    return inputs, benchmarks, settings.data_dir / "review"


def _save(text: str, folder: Path, name: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}-{datetime.now(UTC):%Y%m%d-%H%M%S}.md"
    path.write_text(text)
    typer.echo(text)
    typer.echo(f"Saved: {path}")


def v21_report() -> None:
    """Run the locked v1 vs v2.1 study and save the report."""
    inputs, benchmarks, folder = _load()
    _save(_report(inputs, benchmarks), folder, "v21")


def v1_guard_report() -> None:
    """One extra test: v1 plus only the VIX jump guard (counted as a post-study test)."""
    inputs, benchmarks, folder = _load()
    _save(_guard_report(inputs, benchmarks), folder, "v1-guard")


def _guard_report(inputs: StudyInputs, benchmarks: dict[str, pd.Series]) -> str:
    base = v1_config(inputs)
    guarded = replace(base, extra_weak=inputs.vix_guard)
    lines = ["# v1 vs v1 + VIX jump guard only (extra test, after the locked study)"]
    curves: dict[str, pd.Series] = {}
    for slip in SLIPPAGES:
        lines += ["", f"## Slippage {slip:.2%}", "", *HEAD]
        for name, config in (("v1", base), ("v1 + VIX guard", guarded)):
            equity = run(inputs.data, with_slippage(config, slip))
            curves.setdefault(name, equity)
            lines.append(_row(name, numbers(equity)))
    lines += ["", "## Same rules as the plan's go/no-go (guard vs v1)", ""]
    pairs = {}
    for name, series in benchmarks.items():
        start = max(REPORT_FROM, series.index[0])
        pairs[name] = (numbers(curves["v1 + VIX guard"], start), numbers(series, start))
    checks = go_no_go(numbers(curves["v1"]), numbers(curves["v1 + VIX guard"]), pairs)
    lines += [f"- {'PASS' if ok else 'FAIL'}: {text}" for text, ok in checks]
    lines += ["", "## Yearly restart from cash (the older method)", "", *HEAD]
    for name, config in (("v1", base), ("v1 + VIX guard", guarded)):
        lines.append(_row(name, numbers(_restarted(inputs.data, config))))
    return "\n".join(lines) + "\n"


def _restarted(data: BacktestData, config: MomentumConfig) -> pd.Series:
    """Each calendar year from cash, chained: what a fresh start each January would do."""
    level, parts = 1.0, []
    for year in range(START.year, data.days[-1].year + 1):
        days = [d for d in data.days if d.year == year]
        equity = run(replace(data, days=days), config)
        scaled = equity / float(config.capital) * level
        level = float(scaled.iloc[-1])
        parts.append(scaled)
    chained: pd.Series = pd.concat(parts)
    return chained


def _dividends(
    data: BacktestData,
    prices: SqlPriceRepository,
    events: SqlEventRepository,
    actions: SqlCorporateActionRepository,
) -> dict[date, dict[str, float]]:
    """Yield of the previous raw close, per ex-date and symbol."""
    paid: dict[str, dict[date, float]] = defaultdict(dict)
    for e in events.events_between(data.days[0], data.days[-1]):
        amount = float(dividend_rupees(e.detail)) if e.kind is EventKind.EX_DATE else 0.0
        if amount > 0 and e.symbol in data.bars:
            paid[e.symbol][e.event_date] = amount
    out: dict[date, dict[str, float]] = defaultdict(dict)
    skipped = 0
    for symbol, by_day in paid.items():
        # Special dividends already applied as price adjustments must not be paid twice.
        adjusted = {
            a.ex_date for a in actions.actions_for(symbol) if a.kind is ActionKind.SPECIAL_DIVIDEND
        }
        raw = prices.get_candles(symbol, data.days[0], data.days[-1], adjusted=False)
        closes = pd.Series({c.trade_date: c.close for c in raw}, dtype=float)
        for day, amount in by_day.items():
            before = closes[[d < day for d in closes.index]]
            if day in adjusted or before.empty:
                continue
            rate = amount / float(before.iloc[-1])
            if rate > MAX_YIELD:
                skipped += 1
                continue
            out[day][symbol] = rate
    typer.echo(f"Dividends: {sum(map(len, out.values()))} payments, {skipped} skipped as too big.")
    return dict(out)


def _benchmarks(
    data: BacktestData, dividends: dict[date, dict[str, float]], folder: Path
) -> dict[str, pd.Series]:
    days = list(data.days)
    out: dict[str, pd.Series] = {}
    for label, name in (("Nifty 500", "Nifty 500"), ("Momentum 30", "Nifty200 Momentum 30")):
        closes, yields = index_yields(folder, name, days)
        out[label] = total_return_index(closes, yields)
    equal = equal_weight_top(data)
    extra = _average_yield(data, dividends).reindex(equal.index).fillna(0.0)
    out["Equal-weight top 200"] = (1 + equal.pct_change().fillna(0.0) + extra).cumprod()
    return out


def _average_yield(data: BacktestData, dividends: dict[date, dict[str, float]]) -> pd.Series:
    """Market-wide dividend yield per day, averaged over the universe (equal weight)."""
    return pd.Series(
        {
            d: sum(v for s, v in dividends.get(d, {}).items() if s in data.universe.get(d, set()))
            / max(1, len(data.universe.get(d, set())))
            for d in data.days
        }
    )


def _row(name: str, n: Numbers) -> str:
    return (
        f"| {name} | {n.cagr:.1%} | {n.sharpe:.2f} | {n.max_drawdown:.1%} "
        f"| {n.cagr_without:.1%} | {n.sharpe_without:.2f} |"
    )


HEAD = [
    "| | Yearly return | Sharpe | Worst fall | Return w/o 2021, 2023 | Sharpe w/o |",
    "|---|---|---|---|---|---|",
]


def _report(inputs: StudyInputs, benchmarks: dict[str, pd.Series]) -> str:
    data = inputs.data
    base = v1_config(inputs)
    lines = [f"# v1 vs v2.1, 2019 to {data.days[-1]} (dividends in, Sharpe over 6.5%)"]
    curves: dict[str, pd.Series] = {}
    for slip in SLIPPAGES:
        lines += ["", f"## Changes added one at a time, slippage {slip:.2%}", "", *HEAD]
        for name, config in v21_steps(inputs, base).items():
            equity = run(data, with_slippage(config, slip))
            curves.setdefault(name, equity)
            lines.append(_row(name, numbers(equity)))
    lines += ["", "## Benchmarks", "", *HEAD]
    bench = {name: numbers(series) for name, series in benchmarks.items()}
    lines += [_row(name, n) for name, n in bench.items()]
    lines += [""] + [f"- {n} data from {s.index[0]}." for n, s in benchmarks.items()]
    lines += ["", "## With Rs 1 lakh, slippage 0.10%", "", *HEAD]
    small = v21_steps(inputs, v1_config(inputs, SMALL_CAPITAL))
    lines += [_row(n, numbers(run(data, small[n]))) for n in ("v1", FINAL)]
    lines += _early(curves) + _verdict(curves, benchmarks) + _grid(inputs)
    return "\n".join(lines) + f"\n\nCapital {CAPITAL:,} unless stated.\n"


def _early(curves: dict[str, pd.Series]) -> list[str]:
    lines = ["", "## 2016 to 2018, total return", ""]
    for name in ("v1", FINAL):
        part = curves[name][[d < date(2019, 1, 1) for d in curves[name].index]]
        lines.append(f"- {name}: {part.iloc[-1] / part.iloc[0] - 1:+.1%}")
    return lines


def _verdict(curves: dict[str, pd.Series], benchmarks: dict[str, pd.Series]) -> list[str]:
    pairs = {}
    for name, series in benchmarks.items():
        start = max(REPORT_FROM, series.index[0])  # both sides over the same dates
        pairs[name] = (numbers(curves[FINAL], start), numbers(series, start))
    checks = go_no_go(numbers(curves["v1"]), numbers(curves[FINAL]), pairs)
    lines = ["", "## Go / no-go", ""]
    lines += [f"- {'PASS' if ok else 'FAIL'}: {text}" for text, ok in checks]
    verdict = "GO: v2.1" if all(ok for _, ok in checks) else "NO-GO: keep v1 + practical fixes"
    return [*lines, "", f"**{verdict}**"]


def _grid(inputs: StudyInputs) -> list[str]:
    cells = grid(inputs)
    lines = ["", f"## Robustness grid, v2.1 rules ({len(cells)} settings)", ""]
    lines += ["| Months | Stocks | Exit rank | Return | Sharpe | Worst fall | Return w/o |"]
    lines += ["|---|---|---|---|---|---|---|"]
    lines += [
        f"| {m} | {n} | {e} | {r.cagr:.1%} | {r.sharpe:.2f} | {r.max_drawdown:.1%} "
        f"| {r.cagr_without:.1%} |"
        for m, n, e, r in cells
    ]
    return lines
