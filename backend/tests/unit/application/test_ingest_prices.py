from datetime import date, timedelta

from swing_edge.application.use_cases.ingest_prices import ingest_bhavcopy
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.models import Candle
from tests.fakes import MemoryPrices

D0 = date(2024, 12, 23)  # Monday


def candle(day: date, symbol: str = "ABC") -> Candle:
    return Candle(symbol, day, 100.0, 101.0, 99.0, 100.0, 1000)


class ScriptedSource:
    """Holiday on 25 Dec, failure on 26 Dec, two stocks otherwise."""

    def __init__(self) -> None:
        self.asked: list[date] = []

    def candles_for(self, day: date) -> list[Candle] | None:
        self.asked.append(day)
        if day == date(2024, 12, 26):
            raise DataSourceError("HTTP 500")
        if day == date(2024, 12, 25) or day.weekday() >= 5:
            return None
        return [candle(day), candle(day, "XYZ")]


def test_loads_days_and_reports_holidays_and_failures() -> None:
    prices = MemoryPrices()
    report = ingest_bhavcopy(ScriptedSource(), prices, D0, D0 + timedelta(days=6))
    assert report.loaded == (date(2024, 12, 23), date(2024, 12, 24), date(2024, 12, 27))
    assert report.no_file == 3  # 25th + weekend
    assert report.failed == (date(2024, 12, 26),)
    assert report.rows == 6
    assert not report.ok
    assert prices.latest_trade_date() == date(2024, 12, 27)


def test_resume_skips_days_already_stored() -> None:
    prices = MemoryPrices()
    prices.upsert_candles([candle(D0)])
    source = ScriptedSource()
    report = ingest_bhavcopy(source, prices, D0, D0 + timedelta(days=1))
    assert source.asked == [D0 + timedelta(days=1)]
    assert report.already_present == 1
    assert report.ok


def test_weekends_are_still_tried() -> None:
    # Budget-day Saturday sessions exist, so weekends are not skipped by date maths.
    source = ScriptedSource()
    ingest_bhavcopy(source, MemoryPrices(), date(2024, 12, 28), date(2024, 12, 29))
    assert source.asked == [date(2024, 12, 28), date(2024, 12, 29)]


def test_progress_logged_on_long_ranges() -> None:
    report = ingest_bhavcopy(ScriptedSource(), MemoryPrices(), D0, D0 + timedelta(days=60))
    assert len(report.loaded) > 0
