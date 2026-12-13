from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

from swing_edge.application.use_cases.explain_card import (
    ExplainStores,
    card_reasons,
    reasons_text,
)
from swing_edge.domain.market.events import CorporateEvent, EventKind
from swing_edge.domain.market.news import NewsItem, Sentiment, SentimentLabel
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from tests.fakes import MemoryEvents
from tests.unit.application.test_paper import DAYS, P, stores

T = DAYS[-1]


class News:
    def __init__(self, items: list[NewsItem]) -> None:
        self.items = items

    def news_for(self, symbols, start, end):  # type: ignore[no-untyped-def]
        return [i for i in self.items if i.symbol in symbols and start <= i.known_from <= end]


def item(uid: str, day: date, score: float | None) -> NewsItem:
    mood = Sentiment(SentimentLabel.NEUTRAL, score) if score is not None else None
    return NewsItem(
        uid,
        "UP",
        datetime(day.year, day.month, day.day, 4, tzinfo=UTC),
        "nse",
        "Updates",
        "UP Ltd: Updates",
        "",
        None,
        mood,
    )


def test_reasons_for_every_line() -> None:
    prices, universe, _ = stores()
    news = News([item("a", T - timedelta(days=2), 0.4), item("b", T - timedelta(days=1), None)])
    event = CorporateEvent("UP", T + timedelta(days=5), EventKind.RESULTS, T - timedelta(days=3))
    card = RebalanceCard(
        T, "bullish", (CardLine("FLAT", 3, D(100)),), (CardLine("UP", 5, D(100)),), ("MID",)
    )
    reasons = card_reasons(card, ExplainStores(prices, universe, news, MemoryEvents([event])), P)  # type: ignore[arg-type]
    assert reasons["UP"].startswith("Buy: momentum rank 1 of 3 (6-month return")
    assert "2 filings in 30 days, mood +0.40." in reasons["UP"]
    assert f"Results on {(T + timedelta(days=5)).isoformat()}." in reasons["UP"]
    assert reasons["MID"].startswith("Keep: momentum rank 2 of 3")
    assert reasons["FLAT"] == "Sell: rank fell to 3 of 3 (held stocks are sold below rank 3)."
    text = reasons_text(card, reasons)
    assert text.index("- FLAT:") < text.index("- UP:") < text.index("- MID:")
