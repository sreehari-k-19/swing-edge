import sys

import numpy as np
import pandas as pd
import pytest

from swing_edge.core.errors import ConfigError
from swing_edge.domain.ai.ranker import DEFAULT_RANKER, RankerParams
from swing_edge.infrastructure.ai.lightgbm_ranker import LightGbmRanker, lightgbm_settings


def test_settings_are_shallow_and_repeatable() -> None:
    s = lightgbm_settings(DEFAULT_RANKER)
    assert s["max_depth"] == 3 and s["num_leaves"] == 7
    assert s["deterministic"] and s["num_threads"] == 1 and s["seed"] == 7
    assert lightgbm_settings(RankerParams(max_depth=1))["num_leaves"] == 2


def test_missing_library_is_a_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "lightgbm", None)  # import now raises ImportError
    with pytest.raises(ConfigError, match="make setup-ai"):
        LightGbmRanker(DEFAULT_RANKER)


@pytest.mark.ai
def test_real_lightgbm_learns_a_simple_order() -> None:
    rng = np.random.default_rng(0)
    x = pd.DataFrame({"a": rng.normal(size=2000), "b": rng.normal(size=2000)})
    x.loc[::7, "b"] = np.nan  # missing values are fine
    y = (x["a"] > 0).astype(float) * 0.8 + rng.uniform(0, 0.2, size=2000)
    model = LightGbmRanker(RankerParams(min_child_samples=20))
    with pytest.raises(ConfigError):
        model.predict(x)
    model.fit(x, y)
    pred = model.predict(x)
    assert pred.index.equals(x.index)
    assert pred[x["a"] > 0].mean() > pred[x["a"] <= 0].mean() + 0.5
    again = LightGbmRanker(RankerParams(min_child_samples=20))
    again.fit(x, y)
    assert np.allclose(again.predict(x), pred)  # repeatable
