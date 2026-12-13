from datetime import UTC, date, datetime

import pytest

from swing_edge.core.clock import IST
from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.news import (
    NewsItem,
    Sentiment,
    SentimentLabel,
    is_routine_filing,
    known_from_for,
    material,
    sentiment_text,
)


def ist(day: date, hh: int, mm: int) -> datetime:
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST)


D = date(2026, 12, 11)  # a Friday


def test_known_before_the_close_is_known_that_day() -> None:
    assert known_from_for(ist(D, 9, 0)) == D
    assert known_from_for(ist(D, 15, 30)) == D


def test_after_the_close_is_known_the_next_day() -> None:
    assert known_from_for(ist(D, 15, 31)) == date(2026, 12, 12)
    assert known_from_for(ist(D, 23, 53)) == date(2026, 12, 12)


def test_utc_input_is_converted_to_ist_first() -> None:
    # 10:30 UTC = 16:00 IST: after the close
    assert known_from_for(datetime(2026, 12, 11, 10, 30, tzinfo=UTC)) == date(2026, 12, 12)


def item(**kw: object) -> NewsItem:
    base: dict[str, object] = {
        "uid": "nse:1",
        "symbol": "ABC",
        "published_at": datetime(2026, 12, 11, 4, 0, tzinfo=UTC),
        "source": "nse",
        "category": "Press Release",
        "title": "ABC Ltd: Press Release",
        "text": "ABC won an order.",
        "url": None,
    }
    base.update(kw)
    return NewsItem(**base)  # type: ignore[arg-type]


def test_item_derives_known_from() -> None:
    assert item().known_from == D


def test_item_rejects_naive_time_and_bad_ticker() -> None:
    with pytest.raises(InvalidModelError):
        item(published_at=datetime(2026, 12, 11, 9, 0))  # noqa: DTZ001 - naive on purpose
    with pytest.raises(InvalidModelError):
        item(symbol="bad ticker")


def test_sentiment_bounds_and_text() -> None:
    assert Sentiment(SentimentLabel.POSITIVE, 0.9).score == 0.9
    with pytest.raises(InvalidModelError):
        Sentiment(SentimentLabel.NEGATIVE, -1.5)
    assert sentiment_text(item()) == "Press Release. ABC won an order."
    assert sentiment_text(item(category="", text="")) == "ABC Ltd: Press Release"


def test_routine_filings_are_left_out() -> None:
    assert is_routine_filing("Trading Window")
    assert is_routine_filing("Copy of Newspaper Publication")
    assert is_routine_filing("Analysts/Institutional Investor Meet/Con. Call Updates")
    for kept in (
        "Resignation of Director/KMP/SMP",
        "Spurt in Volume",
        "Change in Auditors",
        "Press Release",
    ):
        assert not is_routine_filing(kept)
    items = [
        item(uid="nse:1", category="Trading Window"),
        item(uid="nse:2", category="Press Release"),
    ]
    assert [i.uid for i in material(items)] == ["nse:2"]
