from datetime import date

from swing_edge.domain.market.validation import (
    IssueKind,
    Severity,
    check_big_moves,
    check_freshness,
    check_indices,
    check_missing,
    check_source_gap,
    is_blocking,
)

D = date(2024, 7, 5)  # Friday


def kinds(issues: list) -> list[IssueKind]:  # type: ignore[type-arg]
    return [i.kind for i in issues]


def test_missing_warns_then_blocks_above_5_percent() -> None:
    expected = {f"S{i}" for i in range(100)}
    few = check_missing(D, expected, expected - {"S1", "S2"})
    assert kinds(few) == [IssueKind.MISSING_CANDLE] * 2
    assert not is_blocking(few)
    many = check_missing(D, expected, expected - {f"S{i}" for i in range(6)})
    assert IssueKind.TOO_MANY_MISSING in kinds(many)
    assert is_blocking(many)
    assert check_missing(D, set(), {"X"}) == []


def test_big_moves_only_above_20_percent() -> None:
    prev = {"UP": 100.0, "DOWN": 100.0, "OK": 100.0, "GONE": 100.0}
    now = {"UP": 120.5, "DOWN": 79.0, "OK": 119.9, "NEW": 50.0}
    issues = check_big_moves(D, prev, now)
    assert [(i.symbol, i.severity) for i in issues] == [
        ("DOWN", Severity.WARNING),
        ("UP", Severity.WARNING),
    ]
    assert "+20.5%" in issues[1].detail


def test_source_gap_warns_then_blocks() -> None:
    primary = {f"S{i}": 100.0 for i in range(10)}
    backup = dict(primary) | {"S0": 100.6, "S1": 100.4}
    issues = check_source_gap(D, primary, backup)
    assert [i.symbol for i in issues] == ["S0"]
    assert not is_blocking(issues)
    bad = dict(primary) | {"S0": 101.0, "S1": 101.0}
    assert is_blocking(check_source_gap(D, primary, bad))
    assert check_source_gap(D, primary, {}) == []


def test_indices_required() -> None:
    issues = check_indices(D, {"NIFTY 50", "INDIA VIX"}, {"NIFTY 50"})
    assert [i.detail for i in issues] == ["INDIA VIX missing"]
    assert is_blocking(issues)


def test_freshness() -> None:
    monday = date(2024, 7, 8)
    assert check_freshness(monday, monday) == []
    assert check_freshness(D, monday) == []  # weekend, plus Monday could be a holiday
    stale = check_freshness(date(2024, 7, 4), monday)  # Friday and Monday both missing
    assert kinds(stale) == [IssueKind.STALE_DATA]
    assert is_blocking(stale)
    assert is_blocking(check_freshness(None, monday))
