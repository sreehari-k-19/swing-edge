from datetime import UTC, date, datetime

import pandas as pd

from swing_edge.application.use_cases.collect_news import collect_news, news_symbols
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.news import NewsItem
from tests.fakes import MemoryUniverse


def news(uid: str, symbol: str, day: date) -> NewsItem:
    when = datetime(day.year, day.month, day.day, 5, 0, tzinfo=UTC)
    return NewsItem(uid, symbol, when, "nse", "Press Release", f"{symbol}: x", "", None)


class Source:
    def __init__(self, items: list[NewsItem], fail: set[date] | None = None) -> None:
        self.items, self.fail, self.calls = items, fail or set(), []  # type: ignore[var-annotated]

    def window(self, start: date, end: date) -> list[NewsItem]:
        self.calls.append((start, end))
        if start in self.fail:
            raise DataSourceError("HTTP 503")
        return [i for i in self.items if start <= i.published_at.date() <= end]


class Repo:
    def __init__(self) -> None:
        self.rows: dict[str, NewsItem] = {}

    def add(self, items: list[NewsItem]) -> int:
        new = [i for i in items if i.uid not in self.rows]
        self.rows.update({i.uid: i for i in new})
        return len(new)


D = date(2026, 11, 2)


def test_weekly_windows_filter_and_skip_duplicates() -> None:
    items = [
        news("a", "ABC", D),
        news("b", "XYZ", date(2026, 11, 10)),
        news("c", "ABC", date(2026, 11, 16)),
    ]
    source, repo = Source(items), Repo()
    report = collect_news(source, repo, {"ABC"}, D, date(2026, 11, 16))  # type: ignore[arg-type]
    assert source.calls == [
        (D, date(2026, 11, 8)),
        (date(2026, 11, 9), date(2026, 11, 15)),
        (date(2026, 11, 16), date(2026, 11, 16)),
    ]
    assert (report.windows, report.fetched, report.added, report.ok) == (3, 3, 2, True)
    again = collect_news(source, repo, {"ABC"}, D, date(2026, 11, 16))  # type: ignore[arg-type]
    assert again.added == 0


def test_failed_window_is_reported_and_others_continue() -> None:
    source = Source([news("a", "ABC", date(2026, 11, 10))], fail={D})
    report = collect_news(source, Repo(), {"ABC"}, D, date(2026, 11, 15))  # type: ignore[arg-type]
    assert report.failed == ("2026-11-02..2026-11-08",) and not report.ok
    assert report.added == 1


def test_news_symbols_union_of_universe_and_holdings() -> None:
    universe = MemoryUniverse()
    universe.replace_range(
        D,
        date(2026, 11, 3),
        pd.DataFrame(
            {
                "trade_date": [D, date(2026, 11, 3)],
                "symbol": ["ABC", "XYZ"],
                "avg_turnover": 3e8,
                "close": 100.0,
            }
        ),
    )
    assert news_symbols(universe, None, D, date(2026, 11, 3)) == {"ABC", "XYZ"}
