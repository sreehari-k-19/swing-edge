"""v3 paper lane: which days the Start/Stop switch was off (user, 2026-12-15). Pure.

Stop blocks new buys only; exits always run. The off days are kept so paper results can be
compared fairly with the backtest.
"""

from collections.abc import Iterable, Sequence
from datetime import date


def off_days(days: Iterable[date], switches: Sequence[tuple[date, bool]]) -> frozenset[date]:
    """Trading days on which new buys were blocked. `switches` are (day, enabled) events.

    A switch counts from its own day: the evening signals of that day are already affected.
    Several events on one day: the last one in the list wins. Default is on.
    """
    ordered = sorted(enumerate(switches), key=lambda item: (item[1][0], item[0]))
    events = [s for _, s in ordered]
    off: set[date] = set()
    for day in days:
        state = True
        for when, enabled in events:
            if when > day:
                break
            state = enabled
        if not state:
            off.add(day)
    return frozenset(off)
