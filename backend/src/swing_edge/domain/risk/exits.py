"""Exit fills for a long trade on one daily bar (spec: backtest bias checks). Pure.

Stops are checked before targets on the same bar: with daily data we cannot know which
came first, so we assume the worse outcome.
"""

from decimal import Decimal
from enum import StrEnum


class ExitKind(StrEnum):
    STOP = "stop"
    TARGET = "target"


def exit_fill(
    open_: Decimal, high: Decimal, low: Decimal, stop: Decimal, target: Decimal
) -> tuple[ExitKind, Decimal] | None:
    """Exit kind and fill price for the bar, or None if neither level was touched.

    A gap below the stop fills at the open (worse than the stop); a gap above the
    target fills at the open too (no better than the open is assumed).
    """
    if open_ <= stop:
        return ExitKind.STOP, open_
    if low <= stop:
        return ExitKind.STOP, stop
    if open_ >= target:
        return ExitKind.TARGET, open_
    if high >= target:
        return ExitKind.TARGET, target
    return None
