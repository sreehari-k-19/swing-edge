from datetime import date, timedelta

from swing_edge.domain.chance.paper import off_days

D0 = date(2026, 12, 14)
DAYS = [D0 + timedelta(days=i) for i in range(10)]


def test_default_is_on() -> None:
    assert off_days(DAYS, []) == frozenset()


def test_stop_then_start_marks_the_days_in_between() -> None:
    switches = [(DAYS[2], False), (DAYS[5], True)]
    assert off_days(DAYS, switches) == frozenset(DAYS[2:5])


def test_still_off_at_the_end_and_later_switch_wins_on_the_same_day() -> None:
    assert off_days(DAYS, [(DAYS[7], False)]) == frozenset(DAYS[7:])
    assert off_days(DAYS, [(DAYS[3], False), (DAYS[3], True)]) == frozenset()


def test_switch_before_the_first_day_counts() -> None:
    assert off_days(DAYS, [(D0 - timedelta(days=5), False)]) == frozenset(DAYS)
