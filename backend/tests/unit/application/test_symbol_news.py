from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta

from swing_edge.application.use_cases.news_checks import NewsCheckStores, inputs_for
from swing_edge.application.use_cases.symbol_news import news_text, symbol_news
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.news import NewsItem, Sentiment, SentimentLabel
from tests.fakes import MemoryEvents

TODAY = date(2026, 12, 14)


def item(uid: str, when: datetime, symbol: str = "INFY") -> NewsItem:
    return NewsItem(
        uid, symbol, when, "nse", "Press Release", f"{symbol} Ltd: x", f"text {uid}", None
    )


class Repo:
    def __init__(self) -> None:
        self.items: dict[str, NewsItem] = {}

    def add(self, items: list[NewsItem]) -> int:
        new = [i for i in items if i.uid not in self.items]
        self.items |= {i.uid: i for i in new}
        return len(new)

    def unscored(self, limit: int, symbols: object = None) -> list[NewsItem]:
        todo = [i for i in self.items.values() if i.sentiment is None]
        if symbols is not None:
            todo = [i for i in todo if i.symbol in symbols]  # type: ignore[operator]
        return todo[:limit]

    def set_sentiment(self, scores: Mapping[str, Sentiment]) -> None:
        for uid, s in scores.items():
            old = self.items[uid]
            self.items[uid] = NewsItem(
                old.uid,
                old.symbol,
                old.published_at,
                old.source,
                old.category,
                old.title,
                old.text,
                old.url,
                s,
            )

    def news_for(self, symbols, start, end):  # type: ignore[no-untyped-def]
        found = [
            i for i in self.items.values() if i.symbol in symbols and start <= i.known_from <= end
        ]
        return sorted(found, key=lambda i: i.published_at)


class Source:
    def __init__(self, items: list[NewsItem], fail: bool = False) -> None:
        self.items, self.fail = items, fail

    def window(self, start: date, end: date) -> list[NewsItem]:
        if self.fail:
            raise DataSourceError("503")
        return [i for i in self.items if start <= i.published_at.date() <= end]


class Scorer:
    def score(self, texts: list[str]) -> list[Sentiment]:
        return [Sentiment(SentimentLabel.POSITIVE, 0.5) for _ in texts]


MORNING = datetime(2026, 12, 14, 4, 0, tzinfo=UTC)  # 09:30 IST
EVENING = datetime(2026, 12, 14, 13, 0, tzinfo=UTC)  # 18:30 IST: known tomorrow


def test_fetch_score_and_show_newest_first() -> None:
    repo = Repo()
    src = Source([item("1", MORNING), item("2", EVENING), item("3", MORNING, "TCS")])
    news = symbol_news("INFY", TODAY, repo, source=src, scorer=Scorer())  # type: ignore[arg-type]
    assert [i.uid for i in news.items] == ["2", "1"]  # after-close filing included, newest first
    assert (news.added, news.scored, news.mood) == (2, 2, 0.5)
    text = news_text(news)
    assert text.startswith("INFY: 2 filings in the last 30 days")
    assert "2026-12-14 18:30 IST  +0.50 positive" in text and "Average mood: +0.50" in text


def test_no_scorer_and_failed_fetch() -> None:
    repo = Repo()
    repo.add([item("1", MORNING)])
    news = symbol_news("INFY", TODAY, repo, source=Source([], fail=True), scorer=None)  # type: ignore[arg-type]
    assert news.fetch_failed and news.scored == 0 and news.mood is None
    text = news_text(news)
    assert "not scored" in text and "n/a (none scored)" in text and "NSE fetch failed" in text


def test_live_inputs_include_after_close_filings() -> None:
    repo = Repo()
    repo.add([item("1", MORNING), item("2", EVENING)])
    stores = NewsCheckStores(repo, MemoryEvents([]), None)  # type: ignore[arg-type]
    backtest = inputs_for({"INFY"}, TODAY, stores, {})[0]
    live = inputs_for({"INFY"}, TODAY, stores, {"INFY": 7}, live=True)[0]
    assert len(backtest.headlines) == 1 and len(live.headlines) == 2
    assert live.momentum_rank == 7 and TODAY + timedelta(days=1) > TODAY
