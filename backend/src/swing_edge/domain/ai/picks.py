"""AI pick list (ADR 0008): untested, tracked on paper. Pure.

The AI chooses which stocks from a fixed pool; quantity, entry (next open) and holding
period stay fixed formulas. The scorecard counts each list as bought equal-weight at the
next open and sold at the next list's fill, with costs.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

import pandas as pd

from swing_edge.core.errors import InvalidModelError

N_PICKS = 5  # ADR 0008
POOL_SIZE = 40  # momentum top 40


@dataclass(frozen=True, slots=True)
class PickFacts:
    """Public facts about one pool stock, known at the close of the pick day."""

    symbol: str
    rank: int
    ret_1m: float | None
    ret_3m: float | None
    mom_6_1: float | None
    below_high: float | None  # 0.03 = 3% below the 52-week high
    vol_60: float | None
    maxdd_3m: float | None  # worst drop from a high within 3 months (negative)
    turnover_trend: float | None  # 20-day / 60-day average trading value
    filings_90d: int
    negative_filings_90d: int
    mood_90d: float | None  # mean FinBERT score
    next_event: tuple[date, str] | None
    live_move: float | None = None  # today's live price vs the last close (ADR 0014 amendment)


class TimingHint(StrEnum):
    NOW = "now"
    WAIT = "wait"


class SizeHint(StrEnum):
    NORMAL = "normal"
    SMALLER = "smaller"


@dataclass(frozen=True, slots=True)
class PickAdvice:
    """ADR 0009 option A: advice shown to the human; never changes the fixed plan."""

    timing: TimingHint
    timing_why: str
    size: SizeHint
    size_why: str
    stop_idea: str  # in words, never a price
    hold_idea: str


@dataclass(frozen=True, slots=True)
class AiPick:
    symbol: str
    conviction: float  # 0..1, the model's own confidence (not a probability)
    reasons_for: tuple[str, ...]
    reasons_against: tuple[str, ...]
    risks: tuple[str, ...]
    summary: str
    advice: PickAdvice | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.conviction <= 1.0:
            raise InvalidModelError(f"{self.symbol}: conviction {self.conviction} outside [0, 1]")


@dataclass(frozen=True, slots=True)
class AiPickList:
    as_of: date
    regime: str | None
    picks: tuple[AiPick, ...]
    model: str
    prompt_hash: str

    def __post_init__(self) -> None:
        symbols = [p.symbol for p in self.picks]
        if len(set(symbols)) != len(symbols):
            raise InvalidModelError(f"{self.as_of}: a stock is picked twice: {symbols}")


_RULES = """Rules:
- Choose only from the stocks listed below. Use only these facts, no outside knowledge.
- Do not give any quantity, price target or stop price: those are fixed by formulas.
- Prefer steady, broad strength; be wary of one-off spikes, very high volatility, many
  negative filings and results due within days.
- For each pick give reasons for, reasons against, risks, a conviction from 0 to 1 and a
  one-line summary.
- Also give advice for each pick (shown to a human; it never changes the plan): timing
  "now" or "wait" with why, size "normal" or "smaller" with why, a stop idea in words
  (no price) and a holding idea. Answer with JSON only, matching the schema you were given."""


def _pct(x: float | None) -> str:
    return "n/a" if x is None or math.isnan(x) else f"{x:+.0%}"


def fact_line(f: PickFacts) -> str:
    """One prompt line of public facts about a pool stock."""
    event = f"{f.next_event[1]} {f.next_event[0].isoformat()}" if f.next_event else "none"
    mood = "n/a" if f.mood_90d is None else f"{f.mood_90d:+.2f}"
    trend = "n/a" if f.turnover_trend is None else f"x{f.turnover_trend:.1f}"
    vol = "n/a" if f.vol_60 is None else f"{f.vol_60:.0%}"
    high = "n/a" if f.below_high is None else f"{f.below_high:.0%} below"
    live = "" if f.live_move is None else f" | live today {_pct(f.live_move)} vs last close"
    return (
        f"{f.symbol} | rank {f.rank} | 1m {_pct(f.ret_1m)} | 3m {_pct(f.ret_3m)} | "
        f"6-1 {_pct(f.mom_6_1)} | 52w high {high} | vol {vol} | worst 3m drop "
        f"{_pct(f.maxdd_3m)} | trading value {trend} | filings 90d {f.filings_90d} "
        f"({f.negative_filings_90d} negative, mood {mood}) | next event {event}{live}"
    )


def build_picks_prompt(
    as_of: date, regime: str | None, pool: Sequence[PickFacts], n: int = N_PICKS
) -> str:
    """Prompt: the task, the rules, then one fact line per pool stock (by rank)."""
    count = min(n, len(pool))
    lines = [
        "You help a personal research tool for NSE stocks. A human checks every pick.",
        f"Date: {as_of.isoformat()}. Market regime: regime: {regime or 'unknown'}.",
        f"Pick up to {count} stocks to hold for about one month.",
        _RULES,
        "",
        f"Stocks ({len(pool)}, momentum rank order):",
    ]
    lines += [fact_line(f) for f in sorted(pool, key=lambda f: f.rank)]
    return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class PickPeriod:
    as_of: date
    fill_day: date
    exit_day: date
    symbols: tuple[str, ...]
    ret: float  # equal-weight return after round-trip costs
    is_open: bool  # still held (no later list yet): marked at the latest close
    stock_returns: tuple[tuple[str, float], ...] = ()  # per stock, before costs


def scorecard(
    lists: Sequence[tuple[date, tuple[str, ...]]],
    opens: pd.DataFrame,
    closes: pd.DataFrame,
    days: Sequence[date],
    *,
    round_trip_cost: float,
) -> tuple[list[PickPeriod], pd.Series]:
    """Each list: buy at the next open, sell at the next list's fill (or mark at the last close)."""
    ordered = sorted(lists)
    fills = [_next_day(days, t) for t, _ in ordered]
    periods: list[PickPeriod] = []
    for i, ((as_of, symbols), fill) in enumerate(zip(ordered, fills, strict=True)):
        if fill is None or not symbols:
            continue
        nxt = fills[i + 1] if i + 1 < len(fills) else None
        exit_day = nxt if nxt is not None else days[-1]
        rets = [
            _stock_ret(s, fill, exit_day, opens, closes, at_open=nxt is not None) for s in symbols
        ]
        valid = [r for r in rets if r is not None]
        if valid:
            ret = sum(valid) / len(valid) - round_trip_cost
            each = tuple((s, r) for s, r in zip(symbols, rets, strict=True) if r is not None)
            periods.append(
                PickPeriod(as_of, fill, exit_day, tuple(symbols), ret, nxt is None, each)
            )
    equity = pd.Series(
        [math.prod(1 + p.ret for p in periods[: i + 1]) for i in range(len(periods))],
        index=[p.exit_day for p in periods],
        dtype=float,
    )
    return periods, equity


def _next_day(days: Sequence[date], day: date) -> date | None:
    later = [d for d in days if d > day]
    return later[0] if later else None


def _stock_ret(
    symbol: str,
    fill: date,
    exit_day: date,
    opens: pd.DataFrame,
    closes: pd.DataFrame,
    *,
    at_open: bool,
) -> float | None:
    if symbol not in opens.columns:
        return None
    entry = _num(opens.at[fill, symbol]) if fill in opens.index else math.nan
    exit_frame = opens if at_open else closes
    price = _num(exit_frame.at[exit_day, symbol]) if exit_day in exit_frame.index else math.nan
    if math.isnan(price):  # stopped trading: exit at its last close
        history = closes.loc[:exit_day, symbol].dropna()
        price = _num(history.iloc[-1]) if not history.empty else math.nan
    if math.isnan(entry) or math.isnan(price) or entry <= 0:
        return None
    return price / entry - 1


def _num(value: object) -> float:
    """A pandas cell as float; NaN when missing or not a number."""
    try:
        return float(value)  # type: ignore[arg-type]  # pandas cells are loosely typed
    except (TypeError, ValueError):
        return math.nan


def pick_list_text(picks: AiPickList) -> str:
    """Telegram / CLI text. Says plainly that the list is untested and needs a human check."""
    weight = 1 / len(picks.picks) if picks.picks else 0.0
    lines = [
        f"AI picks for {picks.as_of} (UNTESTED - check each one yourself; model {picks.model})",
        f"Equal weight {weight:.0%} each, buy at the next open, hold to the next list.",
    ]
    for p in sorted(picks.picks, key=lambda p: -p.conviction):
        lines.append(f"- {p.symbol} (conviction {p.conviction:.0%}): {p.summary}")
        if p.reasons_for:
            lines.append(f"    for: {'; '.join(p.reasons_for)}")
        if p.reasons_against:
            lines.append(f"    against: {'; '.join(p.reasons_against)}")
        if p.risks:
            lines.append(f"    risks: {'; '.join(p.risks)}")
        if p.advice is not None:
            a = p.advice
            lines.append(
                f"    AI advice (plan unchanged): timing {a.timing.value} ({a.timing_why}); "
                f"size {a.size.value} ({a.size_why}); stop idea: {a.stop_idea}; hold: {a.hold_idea}"
            )
    if not picks.picks:
        lines.append("- The model picked nothing this time.")
    lines.append("AI text can be wrong. Not tested on history. Paper trading only.")
    return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class AdviceGroup:
    label: str  # e.g. "timing: wait"
    count: int
    mean_return: float
    worst_return: float


def advice_summary(lists: Sequence[AiPickList], periods: Sequence[PickPeriod]) -> list[AdviceGroup]:
    """Per advice value: how the advised stocks did (before costs). Measures option A."""
    advice = {
        (pl.as_of, p.symbol): p.advice for pl in lists for p in pl.picks if p.advice is not None
    }
    groups: dict[str, list[float]] = {}
    for period in periods:
        for symbol, ret in period.stock_returns:
            a = advice.get((period.as_of, symbol))
            if a is None:
                continue
            groups.setdefault(f"timing: {a.timing.value}", []).append(ret)
            groups.setdefault(f"size: {a.size.value}", []).append(ret)
    return [
        AdviceGroup(label, len(r), sum(r) / len(r), min(r)) for label, r in sorted(groups.items())
    ]
