"""Signals: a stock that passed the technical setup on a given day."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from types import MappingProxyType

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import Regime, validate_ticker

MIN_SCORE = 0.0
MAX_SCORE = 100.0


class SetupType(StrEnum):
    """Technical setups (spec: strategy, Gate 3). v1 runs TREND_PULLBACK only."""

    TREND_PULLBACK = "trend_pullback"
    BREAKOUT = "breakout"
    RS_LEADER = "rs_leader"


@dataclass(frozen=True, slots=True)
class Signal:
    """A setup found at `as_of` close. `features` is the snapshot logged to the journal."""

    symbol: str
    as_of: date
    setup: SetupType
    regime: Regime
    close: float
    score: float = 0.0
    features: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate_ticker(self.symbol)
        if not (math.isfinite(self.close) and self.close > 0):
            raise InvalidModelError(f"{self.symbol}: close must be > 0")
        if not MIN_SCORE <= self.score <= MAX_SCORE:
            raise InvalidModelError(f"{self.symbol}: score {self.score} outside 0-100")
        # Copy and freeze so the snapshot cannot change after creation.
        object.__setattr__(self, "features", MappingProxyType(dict(self.features)))
