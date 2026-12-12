"""Corporate events for the event filter (spec: Gate 4). Pure.

Point-in-time: an event can block a trade only if it was already known (announced)
on the setup day. `known_from` is the announcement date.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import validate_ticker


class EventKind(StrEnum):
    RESULTS = "results"
    BOARD_MEETING = "board_meeting"
    EX_DATE = "ex_date"


@dataclass(frozen=True, slots=True)
class CorporateEvent:
    symbol: str
    event_date: date
    kind: EventKind
    known_from: date
    detail: str = ""

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if self.known_from > self.event_date:
            raise InvalidModelError(
                f"{self.symbol} {self.event_date}: known_from {self.known_from} is after the event"
            )


def blocking_events(
    events: Iterable[CorporateEvent], symbol: str, window_start: date, window_end: date, as_of: date
) -> list[CorporateEvent]:
    """Events of `symbol` inside [window_start, window_end] that were known on `as_of`."""
    return sorted(
        (
            e
            for e in events
            if e.symbol == symbol
            and window_start <= e.event_date <= window_end
            and e.known_from <= as_of
        ),
        key=lambda e: (e.event_date, e.kind),
    )
