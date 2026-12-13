"""Use case: LLM news check on a rebalance card's buys (Phase 2 step 6, shadow mode).

The card is never changed. Analysts are tried in order (Gemini, then Ollama); a check
already stored for the same facts is reused, so the same question is never sent twice.
"""

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import date, timedelta

from swing_edge.application.ports.models import NewsAnalyst, NewsCheckRepository
from swing_edge.application.ports.repositories import EventRepository, NewsRepository
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.ai.news_check import (
    EVENT_DAYS,
    NEWS_DAYS,
    Headline,
    NewsCheck,
    NewsCheckInput,
    build_prompt,
    prompt_hash,
)
from swing_edge.domain.market.news import material
from swing_edge.domain.portfolio.rebalance import RebalanceCard

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class NewsCheckStores:
    news: NewsRepository
    events: EventRepository
    checks: NewsCheckRepository


@dataclass(frozen=True, slots=True)
class NewsCheckReport:
    checks: tuple[NewsCheck, ...]
    asked: int  # sent to an analyst (not from the cache)
    failed: tuple[str, ...]  # symbols no analyst could check


def check_inputs(
    card: RebalanceCard, stores: NewsCheckStores, ranks: Mapping[str, int]
) -> list[NewsCheckInput]:
    """Facts for each buy, known by the card's close (point-in-time)."""
    return inputs_for({line.symbol for line in card.buys}, card.as_of, stores, ranks)


def inputs_for(
    symbols: Set[str],
    day: date,
    stores: NewsCheckStores,
    ranks: Mapping[str, int],
    *,
    live: bool = False,
) -> list[NewsCheckInput]:
    """Facts for each symbol, known by `day` (point-in-time).

    `live=True` (a check run now, not a backtest) also includes filings made after
    today's close, which count as known tomorrow.
    """
    last = day + timedelta(days=1) if live else day
    news = material(stores.news.news_for(symbols, day - timedelta(days=NEWS_DAYS), last))
    events = stores.events.events_between(day, day + timedelta(days=EVENT_DAYS))
    out = []
    for s in sorted(symbols):
        items = [i for i in news if i.symbol == s]
        company = items[-1].title.split(":")[0] if items else s
        heads = tuple(
            Headline(i.known_from, i.category, i.text, i.sentiment.score if i.sentiment else None)
            for i in items
        )
        evs = tuple(
            (e.event_date, e.kind.value) for e in events if e.symbol == s and e.known_from <= day
        )
        out.append(NewsCheckInput(s, day, company, ranks.get(s), heads, evs))
    return out


def run_news_checks(
    card: RebalanceCard,
    stores: NewsCheckStores,
    analysts: Sequence[NewsAnalyst],
    ranks: Mapping[str, int],
) -> NewsCheckReport:
    return run_checks(check_inputs(card, stores, ranks), stores, analysts)


def run_checks(
    inputs: Sequence[NewsCheckInput], stores: NewsCheckStores, analysts: Sequence[NewsAnalyst]
) -> NewsCheckReport:
    """Check each input: reuse a stored answer for the same facts, else ask analysts in order."""
    checks: list[NewsCheck] = []
    failed: list[str] = []
    asked = 0
    for inp in inputs:
        cached = stores.checks.get(prompt_hash(build_prompt(inp)))
        if cached is not None:
            checks.append(cached)
            continue
        check = _ask(inp, analysts)
        if check is None:
            failed.append(inp.symbol)
            continue
        asked += 1
        stores.checks.add(check)
        checks.append(check)
    return NewsCheckReport(tuple(checks), asked, tuple(failed))


def _ask(inp: NewsCheckInput, analysts: Sequence[NewsAnalyst]) -> NewsCheck | None:
    for analyst in analysts:
        try:
            return analyst.analyse(inp)
        except DataSourceError as exc:
            log.warning("analyst_failed", analyst=analyst.name, symbol=inp.symbol, error=str(exc))
    return None


def checks_text(as_of: date, report: NewsCheckReport, title: str | None = None) -> str:
    """Telegram / CLI text. Shadow mode: says plainly that nothing changes."""
    head = title or f"AI news check for the {as_of} card"
    lines = [f"{head} (shadow mode: changes nothing)"]
    order = {"risk_flag": 0, "caution": 1, "confirm": 2}
    for c in sorted(report.checks, key=lambda c: (order[c.verdict.value], c.symbol)):
        flags = f" [{', '.join(f.value for f in c.red_flags)}]" if c.red_flags else ""
        lines.append(f"- {c.symbol}: {c.verdict.value}{flags} ({c.confidence:.0%}) {c.summary}")
    if report.failed:
        lines.append(f"AI not run for: {', '.join(report.failed)}")
    lines.append("AI text can be wrong. Paper trading only.")
    return "\n".join(lines)
