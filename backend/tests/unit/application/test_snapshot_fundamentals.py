from collections.abc import Sequence
from datetime import date

from swing_edge.application.use_cases.snapshot_fundamentals import snapshot_fundamentals
from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot

DAY = date(2026, 12, 12)


class Source:
    def snapshot(self, symbol: str, as_of: date) -> FundamentalsSnapshot | None:
        if symbol == "FAIL":
            raise DataSourceError("429")
        if symbol == "EMPTY":
            return None
        return FundamentalsSnapshot(symbol, as_of, "yfinance", roe_pct=12.0)


class Repo:
    def __init__(self) -> None:
        self.saved: list[FundamentalsSnapshot] = []

    def upsert_snapshots(self, snapshots: Sequence[FundamentalsSnapshot]) -> int:
        self.saved += snapshots
        return len(snapshots)

    def latest_known(self, symbol: str, day: date) -> FundamentalsSnapshot | None:
        return None


def test_saves_and_reports() -> None:
    repo = Repo()
    report = snapshot_fundamentals(Source(), repo, ["AAA", "EMPTY", "FAIL", "BBB"], DAY)
    assert (report.saved, report.empty, report.failed) == (2, ("EMPTY",), ("FAIL",))
    assert [s.symbol for s in repo.saved] == ["AAA", "BBB"]
