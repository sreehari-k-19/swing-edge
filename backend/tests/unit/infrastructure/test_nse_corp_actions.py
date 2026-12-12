import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from swing_edge.core.clock import FixedClock
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.adjustment import ActionKind
from swing_edge.infrastructure.market_data.nse_corp_actions import (
    NseCorporateActionSource,
    corp_actions_url,
    parse_corp_actions,
    parse_subject,
)
from swing_edge.infrastructure.market_data.raw_cache import RawCache

B, S = ActionKind.BONUS, ActionKind.SPLIT


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("Bonus 1:1", [(B, 2.0)]),
        ("Bonus 3 : 2", [(B, 2.5)]),
        ("Annual General Meeting / Dividend - Rs 3/- Per Share / Bonus - 1:2", [(B, 1.5)]),
        (
            "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share",
            [(S, 5.0)],
        ),
        ("Face Value Split (Sub-Division): From Rs 2/- Per Share To Re 1/- Per Share", [(S, 2.0)]),
        ("Face Valus Split (Sub-Division) - From Rs 10/- Per To Rs 2/- Per Share", [(S, 5.0)]),
        ("Face Value Split Rs 10 To Rs 1", [(S, 10.0)]),
        ("Consolidation Of Shares From Re 1/- Per Share To Rs 10/- Per Share", [(S, 0.1)]),
        (
            "Interim Dividend - Rs 1.50/- Per Share / Face Value Split - From Rs 10/- Per Share "
            "To Rs 5/- Per Share (Purpose Revised)",
            [(S, 2.0)],
        ),
        (
            "Bonus 1:1 / Face Value Split From Rs 10/- Per Share To Rs 5/- Per Share",
            [(B, 2.0), (S, 2.0)],
        ),
        ("Scheme Of Arrangement - Bonus Ncrps 1:10", []),
        ("Scheme Of Arrangement - Bonus Debentures 1:1", []),
        ("Dividend - Rs 5/- Per Share", []),
        ("Bonus 0:1", []),
    ],
)
def test_parse_subject(subject: str, expected: list[tuple[ActionKind, float]]) -> None:
    assert parse_subject(subject) == expected


def row(symbol: str, ex: str, subject: str) -> dict[str, str]:
    return {"symbol": symbol, "series": "EQ", "exDate": ex, "subject": subject}


def test_parse_merges_same_day_and_skips_others() -> None:
    raw = json.dumps(
        [
            row("RELIANCE", "28-Oct-2024", "Bonus 1:1"),
            row("ABC", "05-Jan-2015", "Bonus 1:1 / Face Value Split From Rs 10/- To Rs 5/-"),
            row("XYZ", "05-Jan-2015", "Dividend - Rs 5/- Per Share"),
            row("bad sym", "05-Jan-2015", "Bonus 1:1"),
        ]
    ).encode()
    actions = {a.symbol: a for a in parse_corp_actions(raw)}
    assert set(actions) == {"RELIANCE", "ABC"}
    assert (actions["RELIANCE"].kind, actions["RELIANCE"].ratio, actions["RELIANCE"].source) == (
        B,
        2.0,
        "nse",
    )
    assert (actions["ABC"].kind, actions["ABC"].ratio) == (S, 4.0)


@pytest.mark.parametrize("raw", [b"<html>", b'{"error": "x"}'])
def test_bad_payload(raw: bytes) -> None:
    with pytest.raises(DataSourceError):
        parse_corp_actions(raw)


class YearFetcher:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def get(self, url: str) -> bytes | None:
        self.calls.append(url)
        if "2014" in url:
            return None
        year = url.split("from_date=01-01-")[1][:4]
        return json.dumps([row("ABC", f"10-Jun-{year}", "Bonus 1:1")]).encode()


def test_source_caches_past_years_and_refreshes_current_daily(tmp_path: Path) -> None:
    fetcher = YearFetcher()
    clock = FixedClock(datetime(2026, 12, 12, 12, tzinfo=UTC))
    source = NseCorporateActionSource(fetcher, RawCache(tmp_path), clock)
    actions = source.actions_between(date(2025, 1, 1), date(2026, 12, 12))
    assert [a.ex_date for a in actions] == [date(2025, 6, 10), date(2026, 6, 10)]
    source.actions_between(date(2025, 1, 1), date(2026, 12, 12))
    assert len(fetcher.calls) == 2  # both cached
    clock.advance(clock.now() - clock.now() + (datetime(2026, 12, 13, tzinfo=UTC) - clock.now()))
    source.actions_between(date(2025, 1, 1), date(2026, 12, 12))
    assert fetcher.calls[2:] == [corp_actions_url(2026)]  # only current year again


def test_range_filter_and_missing_year(tmp_path: Path) -> None:
    source = NseCorporateActionSource(
        YearFetcher(), RawCache(tmp_path), FixedClock(datetime(2026, 12, 12, tzinfo=UTC))
    )
    assert source.actions_between(date(2025, 7, 1), date(2025, 12, 31)) == []
    with pytest.raises(DataSourceError, match="2014"):
        source.actions_between(date(2014, 1, 1), date(2014, 12, 31))
