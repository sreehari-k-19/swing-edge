"""Model ports for the Phase 2 AI engine."""

from collections.abc import Callable
from datetime import date
from typing import Protocol

import pandas as pd

from swing_edge.domain.ai.news_check import NewsCheck, NewsCheckInput
from swing_edge.domain.ai.ranker import RankerParams


class Ranker(Protocol):
    """Learns an expected-outcome score from features (e.g. LightGBM)."""

    def fit(self, features: pd.DataFrame, target: pd.Series) -> None: ...

    def predict(self, features: pd.DataFrame) -> pd.Series:
        """One score per row, same index; higher = better."""
        ...


RankerFactory = Callable[[RankerParams], Ranker]


class NewsAnalyst(Protocol):
    """An LLM that reads a stock's facts and returns a validated `NewsCheck`."""

    name: str

    def analyse(self, inp: NewsCheckInput) -> NewsCheck:
        """Raises `DataSourceError` when the model is down or answers badly."""
        ...


class NewsCheckRepository(Protocol):
    def get(self, key: str) -> NewsCheck | None:
        """A stored check with this prompt hash, if any."""
        ...

    def add(self, check: NewsCheck) -> None: ...

    def for_day(self, as_of: date) -> list[NewsCheck]: ...
