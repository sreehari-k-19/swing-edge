from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

from swing_edge.application.use_cases import score_news as module
from swing_edge.application.use_cases.score_news import score_news
from swing_edge.domain.market.news import NewsItem, Sentiment, SentimentLabel


def item(n: int) -> NewsItem:
    return NewsItem(
        f"nse:{n}",
        "ABC",
        datetime(2026, 12, 1, 4, 0, tzinfo=UTC),
        "nse",
        "Updates",
        "t",
        f"x{n}",
        None,
    )


class Repo:
    def __init__(self, n: int) -> None:
        self.items = [item(i) for i in range(n)]
        self.scores: dict[str, Sentiment] = {}

    def unscored(self, limit: int, symbols: object = None) -> list[NewsItem]:
        todo = [i for i in self.items if i.uid not in self.scores]
        return todo[::-1][:limit]  # newest first

    def set_sentiment(self, scores: Mapping[str, Sentiment]) -> None:
        self.scores.update(scores)


class Scorer:
    def __init__(self) -> None:
        self.batches: list[int] = []

    def score(self, texts: Sequence[str]) -> list[Sentiment]:
        self.batches.append(len(texts))
        return [Sentiment(SentimentLabel.NEUTRAL, 0.0) for _ in texts]


def test_scores_everything_in_chunks(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(module, "CHUNK", 4)
    repo, scorer = Repo(10), Scorer()
    assert score_news(repo, scorer).scored == 10  # type: ignore[arg-type]
    assert scorer.batches == [4, 4, 2] and len(repo.scores) == 10
    assert score_news(repo, scorer).scored == 0  # type: ignore[arg-type]


def test_limit() -> None:
    repo = Repo(10)
    assert score_news(repo, Scorer(), limit=3).scored == 3  # type: ignore[arg-type]
    assert len(repo.scores) == 3
