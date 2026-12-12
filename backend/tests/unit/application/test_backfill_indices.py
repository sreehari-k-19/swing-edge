from datetime import date, timedelta

from swing_edge.application.use_cases.backfill_indices import backfill_indices
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, Candle, IndexBar
from tests.fakes import MemoryIndices, MemoryPrices

DAYS = [date(2015, 4, 1) + timedelta(days=i) for i in range(4)]


def bar(name: str, day: date, close: float) -> IndexBar:
    return IndexBar(name, day, close, close, close, close)


class Backup:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.fail = fail or set()

    def bars_between(self, index_name: str, start: date, end: date) -> list[IndexBar]:
        if index_name in self.fail:
            raise DataSourceError("down")
        # Backup knows every day except the last, and quotes an NSE day differently.
        return [bar(index_name, d, 999.0) for d in DAYS[:-1] if start <= d <= end]


def setup() -> tuple[MemoryIndices, MemoryPrices]:
    prices = MemoryPrices()
    prices.upsert_candles(Candle("ABC", d, 10.0, 10.0, 10.0, 10.0, 1) for d in DAYS)
    indices = MemoryIndices()
    indices.upsert_bars([bar(NIFTY_50, DAYS[0], 8500.0)])
    indices.upsert_bars([bar(INDIA_VIX, d, 15.0) for d in DAYS])
    return indices, prices


def test_fills_only_missing_and_never_overwrites() -> None:
    indices, prices = setup()
    report = backfill_indices(
        Backup(), indices, prices, [NIFTY_50, INDIA_VIX], start=DAYS[0], end=DAYS[-1]
    )
    assert report.filled == {NIFTY_50: 2, INDIA_VIX: 0}
    assert report.still_missing[NIFTY_50] == (DAYS[-1],)
    assert indices.get_bars(NIFTY_50, DAYS[0], DAYS[0])[0].close == 8500.0  # NSE kept
    assert report.failed == ()


def test_backup_failure_reported() -> None:
    indices, prices = setup()
    report = backfill_indices(
        Backup(fail={NIFTY_50}), indices, prices, [NIFTY_50], start=DAYS[0], end=DAYS[-1]
    )
    assert report.failed == (NIFTY_50,)
    assert report.still_missing[NIFTY_50] == tuple(DAYS[1:])
