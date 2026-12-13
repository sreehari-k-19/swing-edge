"""Use case: FinBERT sentiment for stored news (Phase 2 AI plan, step 3)."""

from collections.abc import Set
from dataclasses import dataclass

from swing_edge.application.ports.market_data import SentimentScorer
from swing_edge.application.ports.repositories import NewsRepository
from swing_edge.domain.market.news import sentiment_text

CHUNK = 512  # items read, scored and saved per round


@dataclass(frozen=True, slots=True)
class SentimentReport:
    scored: int


def score_news(
    repo: NewsRepository,
    scorer: SentimentScorer,
    limit: int | None = None,
    symbols: Set[str] | None = None,
) -> SentimentReport:
    """Score unscored items, newest first, saving after each chunk (safe to stop and resume)."""
    scored = 0
    while limit is None or scored < limit:
        size = CHUNK if limit is None else min(CHUNK, limit - scored)
        items = repo.unscored(size, symbols)
        if not items:
            break
        results = scorer.score([sentiment_text(i) for i in items])
        repo.set_sentiment({i.uid: r for i, r in zip(items, results, strict=True)})
        scored += len(items)
    return SentimentReport(scored)
