"""Model ports for the Phase 2 AI engine."""

from collections.abc import Callable, Sequence
from datetime import date
from typing import Protocol

import pandas as pd

from swing_edge.domain.ai.news_check import NewsCheck, NewsCheckInput
from swing_edge.domain.ai.picks import AiPick, AiPickList
from swing_edge.domain.ai.plan import AiPlan, PlanLine
from swing_edge.domain.ai.ranker import RankerParams
from swing_edge.domain.ai.veto import Veto, VetoList
from swing_edge.domain.lab.spec import StrategySpec
from swing_edge.domain.lab.trials import LabTrial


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


class TradePicker(Protocol):
    """An LLM that chooses stocks from a given pool (ADR 0008). Never sets prices or sizes."""

    name: str

    def pick(self, prompt: str, pool: Sequence[str], n: int) -> tuple[AiPick, ...]:
        """Raises `DataSourceError` when the model is down or answers badly."""
        ...


class PickListRepository(Protocol):
    def save(self, picks: AiPickList) -> None:
        """Store (or replace) the list for its day."""
        ...

    def get(self, as_of: date) -> AiPickList | None: ...

    def all(self) -> list[AiPickList]:
        """Oldest first."""
        ...


class TrialLog(Protocol):
    """Every lab run, counted or not (ADR 0007)."""

    def append(self, trial: LabTrial) -> None: ...

    def counted_since(self, day: date) -> set[str]:
        """Spec hashes of counted trials run on or after `day` (UTC date)."""
        ...

    def all(self) -> list[LabTrial]:
        """Oldest first."""
        ...


class TradePlanner(Protocol):
    """An LLM that makes a full plan inside hard limits (ADR 0009 option C)."""

    name: str

    def plan(self, prompt: str, pool: Sequence[str], n: int) -> tuple[PlanLine, ...]:
        """Raises `DataSourceError` when the model is down or breaks a limit."""
        ...


class PlanRepository(Protocol):
    def save(self, plan: AiPlan) -> None:
        """Store (or replace) the plan for its day."""
        ...

    def get(self, as_of: date) -> AiPlan | None: ...

    def all(self) -> list[AiPlan]:
        """Oldest first."""
        ...


class StrategyProposer(Protocol):
    """An LLM that fills a lab spec form from an idea (ADR 0007). Never sees results."""

    name: str

    def propose(self, prompt: str) -> StrategySpec:
        """Raises `DataSourceError` when the model is down or the spec is invalid."""
        ...


class Vetoer(Protocol):
    """An LLM that may mark card stocks "skip" and nothing else (ADR 0013)."""

    name: str

    def veto(self, prompt: str, card_symbols: Sequence[str]) -> tuple[Veto, ...]:
        """Raises `DataSourceError` when the model is down or breaks a rule."""
        ...


class VetoRepository(Protocol):
    def save(self, vetoes: VetoList) -> None:
        """Store (or replace) the list for its card day."""
        ...

    def get(self, as_of: date) -> VetoList | None: ...

    def all(self) -> list[VetoList]:
        """Oldest first."""
        ...
