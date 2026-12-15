"""Minute-bar loader: parses a recorded reply (trimmed) and never fetches a day twice."""

from datetime import date, time
from decimal import Decimal
from pathlib import Path

from swing_edge.infrastructure.market_data.raw_cache import RawCache
from swing_edge.infrastructure.market_data.upstox_minutes import UpstoxMinuteSource

FIXTURE = Path(__file__).parents[2] / "fixtures" / "upstox_minutes.json"


class Fetcher:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def get(self, url: str) -> bytes | None:
        self.urls.append(url)
        return FIXTURE.read_bytes()


def test_oldest_first_and_cached(tmp_path: Path) -> None:
    fetcher = Fetcher()
    source = UpstoxMinuteSource(
        fetcher, {"INFY": "INE009A01021"}, RawCache(tmp_path), today=date(2026, 12, 15)
    )
    bars = source.bars_for("INFY", date(2025, 6, 2))
    assert [b.at for b in bars] == [time(15, 27), time(15, 28), time(15, 29)]
    assert bars[-1].close == Decimal("1551.0")
    assert source.bars_for("INFY", date(2025, 6, 2)) == bars
    assert len(fetcher.urls) == 1
    assert source.bars_for("UNKNOWN", date(2025, 6, 2)) == []
