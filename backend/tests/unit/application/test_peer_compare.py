from datetime import date

from swing_edge.application.use_cases.peer_compare import peer_views
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot

DAY = date(2026, 12, 1)


class Fundamentals:
    def __init__(self, rows: list[FundamentalsSnapshot]) -> None:
        self.rows = rows

    def latest_known(self, symbol: str, day: date) -> FundamentalsSnapshot | None:
        return next((r for r in self.rows if r.symbol == symbol), None)

    def sector_snapshots(self, sector: str, day: date) -> list[FundamentalsSnapshot]:
        return [r for r in self.rows if r.sector == sector]


def row(symbol: str, roe: float, sector: str | None = "IT") -> FundamentalsSnapshot:
    return FundamentalsSnapshot(symbol, DAY, "t", roe_pct=roe, sector=sector)


def test_views_only_for_known_sector_with_enough_peers() -> None:
    repo = Fundamentals([row("A", 5), row("B", 10), row("C", 20), row("D", 30), row("Z", 9, None)])
    views = peer_views(["A", "Z", "NOPE", "A"], repo, DAY)  # type: ignore[arg-type]
    assert [v.symbol for v in views] == ["A"]  # Z has no sector, NOPE no data, A once
    assert views[0].sector == "IT"
    assert views[0].contradiction is not None and "ROE" in views[0].contradiction


def test_strong_stock_has_no_contradiction() -> None:
    repo = Fundamentals([row("A", 50), row("B", 10), row("C", 20), row("D", 30)])
    (view,) = peer_views(["A"], repo, DAY)  # type: ignore[arg-type]
    assert view.contradiction is None
