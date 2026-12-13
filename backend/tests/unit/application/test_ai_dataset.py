from swing_edge.application.use_cases.ai_dataset import (
    DatasetStores,
    load_dataset_inputs,
    momentum_dataset,
)
from swing_edge.domain.ai.dataset import FEATURES
from tests.unit.application.test_paper import DAYS, P, stores


def test_loads_panels_and_builds_rows() -> None:
    prices, universe, indices = stores()
    st = DatasetStores(prices, universe, indices)
    inp = load_dataset_inputs(st, DAYS[0], DAYS[-1])
    assert set(inp.closes.columns) == {"UP", "MID", "FLAT"}
    assert inp.opens.shape == inp.closes.shape == inp.turnover.shape
    assert inp.vix.iloc[-1] == 14 and inp.nifty.iloc[-1] > inp.nifty.iloc[0]
    data = momentum_dataset(st, DAYS[100], DAYS[-1], P, top_k=2)
    assert not data.empty and set(FEATURES) <= set(data.columns)
    assert data["as_of"].min() >= DAYS[100]
    first = data[data["as_of"] == data["as_of"].min()]
    assert list(first.sort_values("momentum_rank")["symbol"]) == ["UP", "MID"]
