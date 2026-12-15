from datetime import date

from swing_edge.domain.market.fundamentals import FundamentalsSnapshot
from swing_edge.domain.market.peers import MIN_PEERS, compare_to_peers, contradiction_line

DAY = date(2026, 12, 1)


def snap(symbol: str, **kw: float | None) -> FundamentalsSnapshot:
    return FundamentalsSnapshot(symbol, DAY, "t", sector="IT", **kw)  # type: ignore[arg-type]


PEERS = [
    snap(s, roe_pct=r, debt_to_equity=d, profit_growth_pct=g)
    for s, r, d, g in (
        ("AAA", 10.0, 0.5, 5.0),
        ("BBB", 20.0, 1.0, 10.0),
        ("CCC", 30.0, 1.5, 15.0),
    )
]


def test_metrics_use_sector_median_and_direction() -> None:
    me = snap("ME", roe_pct=12.0, debt_to_equity=0.4, profit_growth_pct=-3.0)
    by = {m.key: m for m in compare_to_peers(me, PEERS)}
    assert by["roe_pct"].median == 20.0 and by["roe_pct"].better is False
    assert by["debt_to_equity"].median == 1.0 and by["debt_to_equity"].better is True  # lower wins
    assert by["profit_growth_pct"].better is False


def test_own_row_is_not_a_peer_and_thin_sectors_are_skipped() -> None:
    me = snap("ME", roe_pct=10.0)
    assert compare_to_peers(me, PEERS[:2]) == []  # fewer than MIN_PEERS others
    assert MIN_PEERS == 3
    metrics = compare_to_peers(me, [*PEERS, me])  # itself is dropped, three others remain
    assert [m.peers for m in metrics] == [3]


def test_missing_value_is_skipped() -> None:
    me = snap("ME", roe_pct=None, debt_to_equity=0.4)
    keys = {m.key for m in compare_to_peers(me, PEERS)}
    assert "roe_pct" not in keys and "debt_to_equity" in keys


def test_contradiction_line() -> None:
    me = snap("ME", roe_pct=12.0, debt_to_equity=0.4, profit_growth_pct=-3.0)
    line = contradiction_line(compare_to_peers(me, PEERS))
    assert line is not None and "ROE" in line and "profit growth" in line
    assert "debt" not in line  # debt is better than peers
    good = snap("GOOD", roe_pct=40.0, debt_to_equity=0.1, profit_growth_pct=30.0)
    assert contradiction_line(compare_to_peers(good, PEERS)) is None
    assert contradiction_line([]) is None
