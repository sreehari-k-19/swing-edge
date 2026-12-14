from datetime import UTC, date, datetime

import pandas as pd

from swing_edge.application.use_cases.validate_data import (
    BACKUP_SAMPLE_SIZE,
    expected_data_day,
    validate_day,
    validate_range,
)
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, Candle
from swing_edge.domain.market.validation import IssueKind
from tests.fakes import MemoryIndices, MemoryPrices, MemoryUniverse

THU, FRI = date(2024, 7, 4), date(2024, 7, 5)
FRI_EVENING = datetime(2024, 7, 5, 14, 0, tzinfo=UTC)  # 19:30 IST
BOTH = {NIFTY_50, INDIA_VIX}


def bar(symbol: str, day: date, close: float) -> Candle:
    return Candle(symbol, day, close, close, close, close, 1000)


def setup(fri_closes: dict[str, float]) -> tuple[MemoryPrices, MemoryUniverse]:
    prices = MemoryPrices()
    prices.upsert_candles([bar(s, THU, 100.0) for s in ("AAA", "BBB", "CCC")])
    prices.upsert_candles([bar(s, FRI, c) for s, c in fri_closes.items()])
    universe = MemoryUniverse()
    universe.replace_range(
        THU,
        FRI,
        pd.DataFrame(
            {
                "trade_date": [THU] * 3,
                "symbol": ["AAA", "BBB", "CCC"],
                "avg_turnover": [1.0] * 3,
                "close": [100.0] * 3,
            }
        ),
    )
    return prices, universe


class Backup:
    def __init__(
        self, closes: dict[str, float] | None = None, fail: bool = False, empty: bool = False
    ) -> None:
        self.closes, self.fail, self.empty = closes or {}, fail, empty
        self.asked: list[str] = []

    def closes_for(self, symbols: list[str], day: date) -> dict[str, float]:
        self.asked = symbols
        if self.fail:
            raise DataSourceError("yahoo down")
        if self.empty:
            return {}
        return {s: self.closes.get(s, 100.0) for s in symbols}


def kinds(report) -> list[IssueKind]:  # type: ignore[no-untyped-def]
    return sorted(i.kind for i in report.issues)


def test_clean_day() -> None:
    prices, universe = setup({"AAA": 101.0, "BBB": 99.0, "CCC": 100.0})
    indices = MemoryIndices({FRI: BOTH})
    report = validate_day(FRI, prices, universe, indices, Backup(), now=FRI_EVENING)
    assert report.issues == ()
    assert not report.blocking


def test_problems_found() -> None:
    prices, universe = setup({"AAA": 130.0, "BBB": 99.0})  # CCC missing, AAA +30%
    indices = MemoryIndices({FRI: {NIFTY_50}})
    report = validate_day(FRI, prices, universe, indices, None, now=FRI_EVENING)
    assert kinds(report) == sorted(
        [
            IssueKind.MISSING_CANDLE,
            IssueKind.TOO_MANY_MISSING,
            IssueKind.BIG_MOVE,
            IssueKind.MISSING_INDEX,
        ]
    )
    assert report.blocking


def test_backup_mismatch_and_outage() -> None:
    prices, universe = setup({"AAA": 100.0, "BBB": 100.0, "CCC": 100.0})
    universe.replace_range(
        FRI,
        FRI,
        pd.DataFrame(
            {
                "trade_date": [FRI] * 3,
                "symbol": ["AAA", "BBB", "CCC"],
                "avg_turnover": [1.0] * 3,
                "close": [100.0] * 3,
            }
        ),
    )
    indices = MemoryIndices({FRI: BOTH})
    backup = Backup({"AAA": 102.0})
    report = validate_day(FRI, prices, universe, indices, backup, now=FRI_EVENING)
    assert IssueKind.SOURCE_MISMATCH in kinds(report)
    assert backup.asked == ["AAA", "BBB", "CCC"]  # pool smaller than sample size
    down = validate_day(FRI, prices, universe, indices, Backup(fail=True), now=FRI_EVENING)
    assert kinds(down) == [IssueKind.BACKUP_UNAVAILABLE]
    assert not down.blocking
    nothing = validate_day(FRI, prices, universe, indices, Backup(empty=True), now=FRI_EVENING)
    assert kinds(nothing) == [IssueKind.BACKUP_UNAVAILABLE]  # no closes back: never a silent pass
    assert BACKUP_SAMPLE_SIZE >= 3


def test_stale_and_first_day() -> None:
    prices, universe = setup({"AAA": 100.0, "BBB": 100.0, "CCC": 100.0})
    indices = MemoryIndices({THU: BOTH, FRI: BOTH})
    later = datetime(2024, 7, 10, 14, tzinfo=UTC)  # Wednesday evening, data ends Friday
    assert IssueKind.STALE_DATA in kinds(
        validate_day(FRI, prices, universe, indices, None, now=later)
    )
    first = validate_day(THU, prices, universe, indices, None, now=FRI_EVENING)
    assert first.issues == ()


def test_expected_data_day() -> None:
    assert expected_data_day(datetime(2024, 7, 5, 14, tzinfo=UTC)) == FRI  # 19:30 IST
    assert expected_data_day(datetime(2024, 7, 5, 12, tzinfo=UTC)) == THU  # 17:30 IST
    assert expected_data_day(datetime(2024, 7, 7, 6, tzinfo=UTC)) == FRI  # Sunday


def test_range_summary() -> None:
    prices, universe = setup({"AAA": 100.0, "BBB": 100.0})
    indices = MemoryIndices({THU: BOTH, FRI: BOTH})
    report = validate_range(THU, FRI, prices, universe, indices)
    assert (report.days, report.expected_pairs, report.missing_pairs) == (2, 3, 1)
    assert report.missing_share == 1 / 3
    assert report.blocking_days == (FRI,)
    empty = validate_range(date(2030, 1, 1), date(2030, 1, 2), prices, universe, indices)
    assert empty.missing_share == 0.0
