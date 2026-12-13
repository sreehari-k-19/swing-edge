"""Card explainer (Phase 2 AI plan, section 7). Pure and deterministic.

Each reason is built only from computed facts, so it cannot invent anything. The LLM
news summary is shown separately and labelled as AI text.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

AT_HIGH = 0.005  # within half a percent counts as "at" the 52-week high


class Action(StrEnum):
    BUY = "buy"
    SELL = "sell"
    KEEP = "keep"


@dataclass(frozen=True, slots=True)
class LineFacts:
    symbol: str
    action: Action
    rank: int | None  # momentum rank on the card day; None = not ranked
    ranked: int  # how many stocks were ranked
    exit_rank: int  # buffer: held stocks are sold below this rank
    momentum: float | None  # 6-1 return
    below_high: float | None  # share below the 52-week high (0.03 = 3% below)
    volatility: float | None  # yearly
    filings: int
    mood: float | None  # mean FinBERT score of scored filings, last 30 days
    next_event: tuple[date, str] | None


def explain(f: LineFacts) -> str:
    """One plain sentence (or two) for a card line."""
    if f.action is Action.SELL:
        if f.rank is None:
            return "Sell: no longer ranked (left the universe or too little history)."
        rule = f"held stocks are sold below rank {f.exit_rank}"
        return f"Sell: rank fell to {f.rank} of {f.ranked} ({rule})."
    head = "Buy" if f.action is Action.BUY else "Keep"
    parts = [f"{head}: momentum rank {f.rank or '?'} of {f.ranked}"]
    if f.momentum is not None:
        parts[0] += f" (6-month return, skipping the last month: {f.momentum:+.0%})"
    if f.action is Action.KEEP:
        parts.append(f"still inside the buffer (sold below rank {f.exit_rank})")
    if f.below_high is not None:
        parts.append(
            "at its 52-week high"
            if f.below_high < AT_HIGH
            else f"{f.below_high:.0%} below its 52-week high"
        )
    if f.volatility is not None:
        parts.append(f"volatility {f.volatility:.0%} a year")
    text = ", ".join(parts) + "."
    if f.filings:
        mood = f", mood {f.mood:+.2f}" if f.mood is not None else ""
        text += f" {f.filings} filing{'s' if f.filings != 1 else ''} in 30 days{mood}."
    if f.next_event is not None:
        day, kind = f.next_event
        text += f" {kind.replace('_', ' ').capitalize()} on {day.isoformat()}."
    return text
