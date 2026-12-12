from datetime import date

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.events import CorporateEvent, EventKind, blocking_events

RESULTS = CorporateEvent("ABC", date(2024, 7, 19), EventKind.RESULTS, date(2024, 7, 11))
EX = CorporateEvent("ABC", date(2024, 7, 25), EventKind.EX_DATE, date(2024, 7, 18))
OTHER = CorporateEvent("XYZ", date(2024, 7, 19), EventKind.RESULTS, date(2024, 7, 1))


def test_blocks_known_events_in_window() -> None:
    found = blocking_events(
        [EX, RESULTS, OTHER], "ABC", date(2024, 7, 15), date(2024, 7, 26), as_of=date(2024, 7, 20)
    )
    assert found == [RESULTS, EX]


def test_unknown_on_setup_day_does_not_block() -> None:
    # Results announced on 11 Jul: a setup on 10 Jul could not have known.
    assert (
        blocking_events(
            [RESULTS], "ABC", date(2024, 7, 10), date(2024, 7, 24), as_of=date(2024, 7, 10)
        )
        == []
    )


def test_outside_window() -> None:
    assert (
        blocking_events(
            [RESULTS], "ABC", date(2024, 7, 20), date(2024, 7, 30), as_of=date(2024, 7, 20)
        )
        == []
    )


def test_known_after_event_rejected() -> None:
    with pytest.raises(InvalidModelError):
        CorporateEvent("ABC", date(2024, 7, 1), EventKind.RESULTS, date(2024, 7, 2))
