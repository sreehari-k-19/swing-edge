"""Use case: one stock's latest filings with FinBERT mood, on demand (`ai news SYMBOL`)."""

from dataclasses import dataclass
from datetime import date, timedelta

from swing_edge.application.ports.market_data import NewsSource, SentimentScorer
from swing_edge.application.ports.repositories import NewsRepository
from swing_edge.application.use_cases.collect_news import collect_news
from swing_edge.application.use_cases.score_news import score_news
from swing_edge.core.clock import IST
from swing_edge.core.log import get_logger
from swing_edge.domain.market.news import NewsItem

FETCH_DAYS = 7  # refresh the last week of filings before showing

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class SymbolNews:
    symbol: str
    items: tuple[NewsItem, ...]  # newest first
    added: int  # new filings stored by this run
    scored: int  # filings scored by this run
    fetch_failed: bool

    @property
    def mood(self) -> float | None:
        scores = [i.sentiment.score for i in self.items if i.sentiment is not None]
        return sum(scores) / len(scores) if scores else None


def symbol_news(
    symbol: str,
    today: date,
    repo: NewsRepository,
    *,
    source: NewsSource | None,
    scorer: SentimentScorer | None,
    days: int = 30,
) -> SymbolNews:
    """Refresh (if `source`), score (if `scorer`), then read the last `days` of filings."""
    added, failed = 0, False
    if source is not None:
        report = collect_news(source, repo, {symbol}, today - timedelta(days=FETCH_DAYS), today)
        added, failed = report.added, not report.ok
        if failed:
            log.warning("symbol_news_fetch_failed", symbol=symbol, windows=report.failed)
    scored = score_news(repo, scorer, symbols={symbol}).scored if scorer is not None else 0
    # +1 day: filings after today's close count as known tomorrow, but we want them now
    items = repo.news_for({symbol}, today - timedelta(days=days), today + timedelta(days=1))
    return SymbolNews(symbol, tuple(reversed(items)), added, scored, failed)


def news_text(news: SymbolNews, days: int = 30) -> str:
    """CLI text: one line per filing, newest first, then the average mood."""
    n = len(news.items)
    lines = [f"{news.symbol}: {n} filing{'' if n == 1 else 's'} in the last {days} days"]
    for i in news.items:
        mood = (
            f"{i.sentiment.score:+.2f} {i.sentiment.label.value:8s}"
            if i.sentiment
            else "not scored    "
        )
        when = i.published_at.astimezone(IST)
        lines.append(f"  {when:%Y-%m-%d %H:%M} IST  {mood}  {i.category}: {i.text[:110]}")
    lines.append(
        "Average mood: " + (f"{news.mood:+.2f}" if news.mood is not None else "n/a (none scored)")
    )
    if news.fetch_failed:
        lines.append("Note: NSE fetch failed; showing stored filings only.")
    lines.append("Filings only (no press news). Paper trading only.")
    return "\n".join(lines)
