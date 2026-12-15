"""AI veto lane (ADR 0013, untested, paper only). Pure.

The model may only remove stocks from a v2 card ("skip"), never add one or set a price,
size, stop or target. Plain v2 holdings and the holdings left after the vetoes are run
through the same simulator, so the two lanes differ only by the vetoes.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import pandas as pd

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.ai.picks import PickPeriod, scorecard

MAX_VETOES = 5  # ADR 0013


@dataclass(frozen=True, slots=True)
class Veto:
    symbol: str
    reason: str


@dataclass(frozen=True, slots=True)
class VetoList:
    as_of: date
    vetoes: tuple[Veto, ...]
    model: str
    prompt_hash: str


def validate_vetoes(vetoes: Sequence[Veto], card_symbols: Sequence[str]) -> None:
    """Raise `InvalidModelError` unless every veto is a distinct card stock and not too many."""
    names = [v.symbol for v in vetoes]
    unknown = sorted(set(names) - set(card_symbols))
    if unknown:
        raise InvalidModelError(f"veto of stocks not on the card: {unknown}")
    if len(set(names)) != len(names):
        raise InvalidModelError(f"a stock is vetoed twice: {names}")
    if len(names) > MAX_VETOES:
        raise InvalidModelError(f"at most {MAX_VETOES} vetoes, got {len(names)}")


def apply_vetoes(holdings: Sequence[str], vetoes: Sequence[Veto]) -> tuple[str, ...]:
    """The card's stocks without the vetoed ones, in the same order."""
    skip = {v.symbol for v in vetoes}
    return tuple(s for s in holdings if s not in skip)


def build_veto_prompt(as_of: date, regime: str | None, fact_lines: Sequence[str]) -> str:
    """Prompt: the task, the remove-only rules, then one fact line per card stock."""
    return "\n".join(
        [
            "You help a personal research tool for NSE stocks. A human checks everything.",
            f"Date: {as_of.isoformat()}. Market regime: {regime or 'unknown'}.",
            "A fixed rule set chose the stocks below for the next month.",
            f"You may mark at most {MAX_VETOES} of them as skip, each with a one-line reason.",
            "Rules: only remove, never add a stock. Give no price, size, stop or target.",
            "Use only the facts below, no outside knowledge. Skipping none is allowed and",
            "often right. Answer with JSON only, matching the schema you were given.",
            "",
            f"Stocks ({len(fact_lines)}):",
            *fact_lines,
        ]
    )


@dataclass(frozen=True, slots=True)
class LaneResult:
    periods: tuple[PickPeriod, ...]
    equity: pd.Series  # starts at 1


def veto_scorecards(
    lists: Sequence[tuple[date, tuple[str, ...]]],
    vetoes: Mapping[date, frozenset[str]],
    opens: pd.DataFrame,
    closes: pd.DataFrame,
    days: Sequence[date],
    *,
    round_trip_cost: float,
) -> tuple[LaneResult, LaneResult]:
    """(plain v2 holdings, holdings minus vetoes), same simulator and costs."""
    kept = [(d, tuple(s for s in held if s not in vetoes.get(d, frozenset()))) for d, held in lists]
    plain_p, plain_e = scorecard(lists, opens, closes, days, round_trip_cost=round_trip_cost)
    veto_p, veto_e = scorecard(kept, opens, closes, days, round_trip_cost=round_trip_cost)
    return LaneResult(tuple(plain_p), plain_e), LaneResult(tuple(veto_p), veto_e)


@dataclass(frozen=True, slots=True)
class VetoEffect:
    vetoed_count: int
    mean_vetoed: float | None  # mean stock return of vetoed stocks (before costs)
    mean_kept: float | None  # same for the stocks that stayed


def veto_effect(plain: Sequence[PickPeriod], vetoes: Mapping[date, frozenset[str]]) -> VetoEffect:
    """Did the vetoed stocks do worse than the kept ones? (the whole point of a veto)"""
    gone: list[float] = []
    stayed: list[float] = []
    for period in plain:
        skip = vetoes.get(period.as_of, frozenset())
        for symbol, ret in period.stock_returns:
            (gone if symbol in skip else stayed).append(ret)
    return VetoEffect(
        len(gone),
        sum(gone) / len(gone) if gone else None,
        sum(stayed) / len(stayed) if stayed else None,
    )


def veto_list_text(v: VetoList) -> str:
    """Telegram / CLI text. Says plainly that the AI may only remove stocks and is untested."""
    head = f"AI veto for the card of {v.as_of} (UNTESTED; model {v.model}; paper only)"
    if not v.vetoes:
        return f"{head}\n- Nothing skipped. The v2 card stands as it is."
    lines = [head, "The AI may only say skip. It cannot add a stock or set any number."]
    lines += [f"- skip {x.symbol}: {x.reason}" for x in v.vetoes]
    return "\n".join(lines)
