"""Use case: compare buy times on minute bars, 2022 onward (ADR 0011, step S5). Research.

Same signals, limits and exits for every rule; only the fill changes. Days with no minute
data fall back to the daily open and are counted.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, time
from decimal import Decimal

import pandas as pd

from swing_edge.application.backtest.chance import (
    ChanceConfig,
    ChanceData,
    ChanceResult,
    run_chance,
)
from swing_edge.application.ports.market_data import MinuteBarSource
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.chance.buy_time import (
    BUY_RULES,
    BuyRule,
    EntryFill,
    MinuteBar,
    live_breakout,
    scale_to_daily,
)
from swing_edge.domain.chance.spec import ChanceSpec
from swing_edge.domain.portfolio.stats import portfolio_stats
from swing_edge.domain.risk.money import to_decimal

MINUTES_FROM = date(2022, 1, 3)  # first day Upstox has minute bars
BASE_RULE = "open 9:15"
MAX_FAILURES_IN_A_ROW = 20  # then the source is broken (token, network): stop

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RuleResult:
    name: str
    cagr: float
    sharpe: float
    max_drawdown: float
    trades: int
    mean_r: float
    price_vs_open: float  # average fill vs that day's open; negative = cheaper


@dataclass(slots=True)
class MinuteBook:
    """Minute bars on the daily scale, loaded once; missing days are counted."""

    source: MinuteBarSource
    data: ChanceData
    missing: set[tuple[str, date]] = field(default_factory=set)
    _cache: dict[tuple[str, date], list[MinuteBar]] = field(default_factory=dict)
    _failures: int = 0

    def bars(self, symbol: str, day: date) -> list[MinuteBar]:
        key = (symbol, day)
        if key not in self._cache:
            self._cache[key] = self._load(symbol, day)
            if not self._cache[key]:
                self.missing.add(key)
        return self._cache[key]

    def _load(self, symbol: str, day: date) -> list[MinuteBar]:
        try:
            raw = self.source.bars_for(symbol, day)
        except DataSourceError as exc:
            self._failures += 1
            if self._failures >= MAX_FAILURES_IN_A_ROW:
                raise
            log.warning("minute_bars_failed", symbol=symbol, date=str(day), error=str(exc))
            return []
        self._failures = 0
        return scale_to_daily(raw, self.daily(symbol, day, "open"))

    def daily(self, symbol: str, day: date, column: str) -> Decimal:
        return to_decimal(float(self.data.bars[symbol][column].loc[day]))


def _entry(
    book: MinuteBook, rule: BuyRule, gaps: list[float]
) -> Callable[[str, date], EntryFill | None]:
    def fill(symbol: str, day: date) -> EntryFill | None:
        bars = book.bars(symbol, day)
        open_ = book.daily(symbol, day, "open")
        if not bars:
            high, low = book.daily(symbol, day, "high"), book.daily(symbol, day, "low")
            return EntryFill(open_, high, low)
        found = rule(bars)
        if found is not None:
            gaps.append(float(found.price / open_ - 1))
        return found

    return fill


def _result(name: str, result: ChanceResult, gaps: list[float]) -> RuleResult:
    stats = portfolio_stats(result.equity)
    rs = [float(t.r_multiple) for t in result.trades]
    return RuleResult(
        name,
        stats.cagr,
        stats.sharpe,
        stats.max_drawdown,
        len(rs),
        sum(rs) / len(rs) if rs else 0.0,
        sum(gaps) / len(gaps) if gaps else 0.0,
    )


def compare_buy_times(data: ChanceData, config: ChanceConfig, book: MinuteBook) -> list[RuleResult]:
    """Morning rules and late buys of the same signals (tests a and b)."""
    out = []
    for name, rule in BUY_RULES.items():
        gaps: list[float] = []
        run = run_chance(replace(data, entry=_entry(book, rule, gaps)), config)
        out.append(_result(name, run, gaps))
    return out


def live_signals(
    data: ChanceData,
    leaders: Mapping[date, list[str]],
    spec: ChanceSpec,
    book: MinuteBook,
) -> ChanceData:
    """Test c: buy the moment a leader breaks out during the day.

    Orders are dated the day before (size and market rule use only that close). A leader is
    looked up only if the day's high and volume could have met the rule at all.
    """
    rule = spec.breakout()
    n = rule.lookback
    levels = {s: f["high"].shift(1).rolling(n, min_periods=n).max() for s, f in data.bars.items()}
    volumes = {
        s: f["volume"].shift(1).rolling(n, min_periods=n).mean() for s, f in data.bars.items()
    }
    triggers: dict[date, list[str]] = {}
    fills: dict[tuple[str, date], EntryFill] = {}
    for before, day in zip(data.days, data.days[1:], strict=False):
        fired: list[tuple[time, str]] = []
        for symbol in leaders.get(before, ()):
            frame = data.bars[symbol]
            if day not in frame.index or pd.isna(levels[symbol].get(day)):
                continue
            level = to_decimal(float(levels[symbol][day]))
            need = float(volumes[symbol][day]) * rule.volume_mult
            total = float(frame["volume"].loc[day])
            if float(frame["high"].loc[day]) <= float(level) or total <= need:
                continue
            bars = book.bars(symbol, day)
            found = live_breakout(bars, level, to_decimal(need / total)) if bars else None
            if found is not None:
                fills[symbol, day] = found
                fired.append((found.at or time.max, symbol))
        if fired:
            triggers[before] = [s for _, s in sorted(fired)]
    return replace(data, triggers=triggers, entry=lambda s, d: fills.get((s, d)))


def live_result(data: ChanceData, config: ChanceConfig) -> RuleResult:
    return _result("live intraday breakout", run_chance(data, config), [])


def report_markdown(
    morning: list[RuleResult],
    breakout: list[RuleResult],
    *,
    first: date,
    last: date,
    missing: int,
) -> str:
    lines = [f"# v3 buy-time test, {first} to {last} (in sample, baseline rules)", ""]
    for title, rows in (
        ("Same signals, different buy time", morning),
        ("Breakout only: wait for the close vs buy live", breakout),
    ):
        lines += [f"## {title}", ""]
        lines += ["| Rule | CAGR | Sharpe | Max DD | Trades | Mean R | Price vs open |"]
        lines += ["|---|---|---|---|---|---|---|"]
        lines += [
            f"| {r.name} | {r.cagr:+.1%} | {r.sharpe:.2f} | {r.max_drawdown:.1%} | {r.trades} "
            f"| {r.mean_r:+.2f} | {r.price_vs_open:+.2%} |"
            for r in rows
        ]
        lines.append("")
    lines.append(f"Stock-days with no minute data (daily open used): {missing}.")
    return "\n".join(lines) + "\n"
