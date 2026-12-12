from decimal import Decimal as D

import pytest

from swing_edge.domain.risk.exits import ExitKind, exit_fill

STOP, TARGET = D(480), D(540)


@pytest.mark.parametrize(
    ("bar", "expected"),
    [
        ((D(470), D(475), D(465)), (ExitKind.STOP, D(470))),  # gap past stop: fill at open
        ((D(500), D(505), D(479)), (ExitKind.STOP, STOP)),  # stop touched intraday
        ((D(500), D(545), D(470)), (ExitKind.STOP, STOP)),  # both touched: assume stop first
        ((D(550), D(560), D(548)), (ExitKind.TARGET, D(550))),  # gap above target: open
        ((D(500), D(541), D(495)), (ExitKind.TARGET, TARGET)),  # target touched
        ((D(500), D(520), D(490)), None),  # nothing
    ],
)
def test_exit_fill(bar: tuple[D, D, D], expected: tuple[ExitKind, D] | None) -> None:
    open_, high, low = bar
    assert exit_fill(open_, high, low, STOP, TARGET) == expected
