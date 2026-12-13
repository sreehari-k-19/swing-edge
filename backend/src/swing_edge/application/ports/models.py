"""Model ports for the Phase 2 AI engine."""

from collections.abc import Callable
from typing import Protocol

import pandas as pd

from swing_edge.domain.ai.ranker import RankerParams


class Ranker(Protocol):
    """Learns an expected-outcome score from features (e.g. LightGBM)."""

    def fit(self, features: pd.DataFrame, target: pd.Series) -> None: ...

    def predict(self, features: pd.DataFrame) -> pd.Series:
        """One score per row, same index; higher = better."""
        ...


RankerFactory = Callable[[RankerParams], Ranker]
