"""LightGBM re-ranker (Phase 2 step 5, ADR 0006). Needs the optional `ai` group.

Uses LightGBM's own training API (no scikit-learn). Single-threaded with a fixed seed,
so a run is repeatable.
"""

from typing import Any

import pandas as pd

from swing_edge.core.errors import ConfigError
from swing_edge.domain.ai.ranker import RankerParams


def lightgbm_settings(p: RankerParams) -> dict[str, Any]:
    """LightGBM parameters for `RankerParams` (shallow trees, strong regularisation)."""
    return {
        "objective": "regression",
        "max_depth": p.max_depth,
        "num_leaves": 2**p.max_depth - 1 if p.max_depth > 1 else 2,
        "learning_rate": p.learning_rate,
        "min_data_in_leaf": p.min_child_samples,
        "bagging_fraction": p.subsample,
        "bagging_freq": 1,
        "feature_fraction": p.colsample,
        "lambda_l2": p.reg_lambda,
        "seed": p.seed,
        "deterministic": True,
        "num_threads": 1,
        "verbose": -1,
    }


class LightGbmRanker:
    """`Ranker` on LightGBM; NaN features are handled by the trees."""

    def __init__(self, params: RankerParams) -> None:
        try:
            import lightgbm  # noqa: PLC0415 - optional dependency
        except (ImportError, OSError) as exc:  # OSError: libomp missing on macOS
            raise ConfigError(f"LightGBM not usable ({exc}): run `make setup-ai`") from exc
        self._lgb: Any = lightgbm
        self._params = params
        self._booster: Any = None

    def fit(self, features: pd.DataFrame, target: pd.Series) -> None:
        data = self._lgb.Dataset(features, label=target, free_raw_data=False)
        self._booster = self._lgb.train(
            lightgbm_settings(self._params), data, num_boost_round=self._params.n_estimators
        )

    def predict(self, features: pd.DataFrame) -> pd.Series:
        if self._booster is None:
            raise ConfigError("ranker used before fit")
        return pd.Series(self._booster.predict(features), index=features.index, dtype=float)
