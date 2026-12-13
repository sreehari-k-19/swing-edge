from datetime import UTC, date, datetime
from decimal import Decimal as D

from swing_edge.application.use_cases.news_checks import (
    NewsCheckStores,
    check_inputs,
    checks_text,
    run_news_checks,
)
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.ai.news_check import (
    NewsCheck,
    NewsCheckInput,
    RedFlag,
    Verdict,
    build_prompt,
    prompt_hash,
)
from swing_edge.domain.market.events import CorporateEvent, EventKind
from swing_edge.domain.market.news import NewsItem, Sentiment, SentimentLabel
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from tests.fakes import MemoryEvents

T = date(2026, 12, 31)
CARD = RebalanceCard(T, "bullish", (), (CardLine("ABC", 5, D(100)), CardLine("XYZ", 3, D(50))), ())


class News:
    def __init__(self) -> None:
        self.items = [
            NewsItem(
                "nse:1",
                "ABC",
                datetime(2026, 12, 20, 5, tzinfo=UTC),
                "nse",
                "Press Release",
                "ABC Ltd: Press Release",
                "Order won",
                None,
                Sentiment(SentimentLabel.POSITIVE, 0.8),
            ),
            NewsItem(
                "nse:2",
                "ABC",
                datetime(2027, 1, 2, 5, tzinfo=UTC),
                "nse",
                "Updates",
                "ABC Ltd: Updates",
                "after the card",
                None,
            ),
        ]

    def news_for(self, symbols, start, end):  # type: ignore[no-untyped-def]
        return [i for i in self.items if i.symbol in symbols and start <= i.known_from <= end]


class Checks:
    def __init__(self) -> None:
        self.rows: dict[str, NewsCheck] = {}

    def get(self, key: str) -> NewsCheck | None:
        return self.rows.get(key)

    def add(self, check: NewsCheck) -> None:
        self.rows[check.prompt_hash] = check

    def for_day(self, as_of: date) -> list[NewsCheck]:
        return [c for c in self.rows.values() if c.as_of == as_of]


class Analyst:
    def __init__(self, name: str, verdict: Verdict | None) -> None:
        self.name, self.verdict, self.calls = name, verdict, 0

    def analyse(self, inp: NewsCheckInput) -> NewsCheck:
        self.calls += 1
        if self.verdict is None:
            raise DataSourceError("down")
        flags = (RedFlag.RESULTS,) if self.verdict is Verdict.RISK_FLAG else ()
        return NewsCheck(
            inp.symbol,
            inp.as_of,
            self.verdict,
            flags,
            (),
            (),
            0.7,
            "ok",
            self.name,
            prompt_hash(build_prompt(inp)),
        )


def stores() -> NewsCheckStores:
    event = CorporateEvent("ABC", date(2027, 1, 8), EventKind.RESULTS, date(2026, 12, 28))
    late = CorporateEvent("XYZ", date(2027, 1, 9), EventKind.RESULTS, date(2027, 1, 3))
    return NewsCheckStores(News(), MemoryEvents([event, late]), Checks())  # type: ignore[arg-type]


def test_inputs_are_point_in_time() -> None:
    abc, xyz = check_inputs(CARD, stores(), {"ABC": 2})
    assert abc.company == "ABC Ltd" and abc.momentum_rank == 2
    assert [h.text for h in abc.headlines] == ["Order won"]  # the 2 Jan filing is excluded
    assert abc.headlines[0].sentiment == 0.8
    assert abc.events == ((date(2027, 1, 8), "results"),)
    assert xyz.company == "XYZ" and xyz.events == ()  # announced after the card day


def test_fallback_cache_and_failure() -> None:
    st = stores()
    gemini, ollama = Analyst("gemini", None), Analyst("ollama", Verdict.CONFIRM)
    report = run_news_checks(CARD, st, [gemini, ollama], {})
    assert report.asked == 2 and report.failed == ()
    assert {c.model for c in report.checks} == {"ollama"}
    again = run_news_checks(CARD, st, [gemini, ollama], {})
    assert again.asked == 0 and ollama.calls == 2  # cached: not asked twice
    none = run_news_checks(CARD, stores(), [Analyst("gemini", None)], {})
    assert none.failed == ("ABC", "XYZ") and none.checks == ()


def test_text_puts_flags_first_and_says_shadow_mode() -> None:
    st = stores()
    report = run_news_checks(CARD, st, [Analyst("g", Verdict.RISK_FLAG)], {})
    text = checks_text(T, report)
    assert "shadow mode: changes nothing" in text
    assert "- ABC: risk_flag [results] (70%) ok" in text
    assert text.endswith("Paper trading only.")
    failed = checks_text(T, run_news_checks(CARD, stores(), [], {}))
    assert "AI not run for: ABC, XYZ" in failed
