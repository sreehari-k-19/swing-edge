"""News check on a card's buys (Phase 2 AI plan, section 5). Pure.

Shadow mode: a verdict is stored and shown, it never changes the card. The prompt holds
public facts only (symbol, rank, dated filings, events), never capital or quantities.
"""

import hashlib
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from swing_edge.core.errors import InvalidModelError

MAX_HEADLINES = 25  # newest first; enough for a month of filings of one company
MAX_TEXT = 300  # characters of each filing summary sent to the model
NEWS_DAYS = 30
EVENT_DAYS = 30


class Verdict(StrEnum):
    CONFIRM = "confirm"
    CAUTION = "caution"
    RISK_FLAG = "risk_flag"


class RedFlag(StrEnum):
    GOVERNANCE = "governance"
    REGULATORY = "regulatory"
    PLEDGE = "pledge"
    RESULTS = "results"
    ONE_OFF_SPIKE = "one_off_spike"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Headline:
    day: date
    category: str
    text: str
    sentiment: float | None  # FinBERT score in [-1, 1]


@dataclass(frozen=True, slots=True)
class NewsCheckInput:
    symbol: str
    as_of: date
    company: str
    momentum_rank: int | None
    headlines: tuple[Headline, ...]
    events: tuple[tuple[date, str], ...]  # (date, kind) known by as_of


@dataclass(frozen=True, slots=True)
class NewsCheck:
    symbol: str
    as_of: date
    verdict: Verdict
    red_flags: tuple[RedFlag, ...]
    evidence_for: tuple[str, ...]
    evidence_against: tuple[str, ...]
    confidence: float
    summary: str
    model: str
    prompt_hash: str

    def __post_init__(self) -> None:
        if not 0.0 <= self.confidence <= 1.0:
            raise InvalidModelError(f"{self.symbol}: confidence {self.confidence} outside [0, 1]")


_INSTRUCTIONS = """You check stock news for a personal research tool. Use ONLY the facts below.
Do not use outside knowledge. Do not recommend buying or selling, and never suggest
prices, quantities or targets. If the facts are thin, say so and use "confirm" with low
confidence.

Verdict meanings:
- confirm: nothing in the facts argues against holding this momentum stock for a month
- caution: something worth a human look (e.g. a large one-off order, a rating cut)
- risk_flag: a serious red flag in the facts (fraud or governance issue, regulator
  action, promoter pledge, a results shock, a price spike from a one-off event such as
  a takeover offer)

Answer with JSON only, matching the schema you were given."""


def build_prompt(inp: NewsCheckInput) -> str:
    """The full prompt: instructions, then the facts (newest filings first)."""
    lines = [
        _INSTRUCTIONS,
        "",
        f"Stock: {inp.symbol} ({inp.company})",
        f"Date: {inp.as_of.isoformat()}",
        f"Momentum rank among universe stocks: {inp.momentum_rank or 'unknown'}",
        f"Company filings in the last {NEWS_DAYS} days (newest first):",
    ]
    picked = sorted(inp.headlines, key=lambda h: h.day, reverse=True)[:MAX_HEADLINES]
    if not picked:
        lines.append("- none")
    for h in picked:
        mood = "n/a" if h.sentiment is None else f"{h.sentiment:+.2f}"
        lines.append(
            f"- {h.day.isoformat()} | {h.category} | sentiment {mood} | {h.text[:MAX_TEXT]}"
        )
    lines.append(f"Known events in the next {EVENT_DAYS} days:")
    lines += [f"- {d.isoformat()} {kind}" for d, kind in inp.events] or ["- none"]
    return "\n".join(lines)


def prompt_hash(prompt: str) -> str:
    """Cache key: the same prompt is never sent twice."""
    return hashlib.sha256(prompt.encode()).hexdigest()[:32]
