import pandas as pd
import pytest

from swing_edge.application.backtest import rerank_validation as rv
from swing_edge.application.backtest.momentum import MomentumConfig
from swing_edge.domain.ai.dataset import FEATURES
from swing_edge.domain.ai.ranker import DEFAULT_RANKER, RankerParams, ranker_variants
from swing_edge.domain.portfolio.momentum import month_ends
from tests.unit.application.backtest.test_momentum_engine import DAYS, P, data

GROWTH = {"UP": 0.002, "MID": 0.001, "FLAT": 0.0, "DOWN": -0.001}


def dataset() -> pd.DataFrame:
    rows = []
    for t in month_ends(DAYS):
        for rank, (s, g) in enumerate(GROWTH.items(), start=1):
            row = dict.fromkeys(FEATURES, 0.0)
            row |= {"as_of": t, "symbol": s, "momentum_rank": rank, "mom_6_1": g, "label": g}
            rows.append(row)
    return pd.DataFrame(rows)


class Model:
    def __init__(self, sign: float) -> None:
        self.sign = sign

    def fit(self, features: pd.DataFrame, target: pd.Series) -> None:
        assert not features.empty and target.between(0, 1).all()

    def predict(self, features: pd.DataFrame) -> pd.Series:
        return features["mom_6_1"] * self.sign


def factory(sign: float):  # type: ignore[no-untyped-def]
    return lambda params: Model(sign)


@pytest.fixture(autouse=True)
def small_train(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rv, "MIN_TRAIN_ROWS", 10)


def test_agreeing_model_equals_plain_momentum() -> None:
    cfg = MomentumConfig(params=P)
    result = rv.rerank_walk_forward(data(), dataset(), factory(1.0), DEFAULT_RANKER, cfg)
    assert [y.year for y in result.years] == [2022]  # 3 training years, 1 test year
    pd.testing.assert_series_equal(result.plain, result.rerank)
    assert rv.better_years(result) == (0, 1)


def test_contrary_model_does_worse() -> None:
    cfg = MomentumConfig(params=P)
    result = rv.rerank_walk_forward(data(), dataset(), factory(-1.0), DEFAULT_RANKER, cfg)
    year = result.years[0]
    assert year.rerank_return < year.plain_return and year.train_rows > 0


def test_too_little_training_keeps_plain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rv, "MIN_TRAIN_ROWS", 10_000)
    orders, n = rv.year_orders(dataset(), factory(-1.0), DEFAULT_RANKER, 2022)
    assert orders == {} and n > 0


def test_variants_run_each_setting() -> None:
    seen: list[RankerParams] = []

    def spy(params: RankerParams) -> Model:
        seen.append(params)
        return Model(1.0)

    out = rv.variant_results(data(), dataset(), spy, ranker_variants(), MomentumConfig(params=P))
    assert len(out) == 7 and len(set(seen)) == 7
