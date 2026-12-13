import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from swing_edge.domain.ai.dataset import FEATURES, DatasetInputs, build_dataset
from swing_edge.domain.portfolio.momentum import MomentumParams

P = MomentumParams(lookback=40, skip=5, top_n=2, buffer_rank=3)
DAYS = [d for d in (date(2024, 1, 1) + timedelta(days=i) for i in range(500)) if d.weekday() < 5]
GROWTH = {"A": 0.004, "B": 0.003, "C": 0.002, "D": 0.001, "E": 0.0}


def inputs(closes: pd.DataFrame | None = None, members: set[str] | None = None) -> DatasetInputs:
    idx = pd.Index(DAYS)
    if closes is None:
        closes = pd.DataFrame(
            {s: [100 * (1 + g) ** i for i in range(len(DAYS))] for s, g in GROWTH.items()},
            index=idx,
        )
    opens = closes * 1.001  # opens a little above the prior close
    universe = {d: frozenset(members or set(GROWTH)) for d in DAYS}
    # a wiggle, so Nifty's returns vary and beta is defined
    nifty = pd.Series(
        [1000 * 1.001**i * (1 + 0.01 * math.sin(i)) for i in range(len(DAYS))], index=idx
    )
    return DatasetInputs(
        closes=closes,
        opens=opens,
        turnover=closes * 1e5,
        universe=universe,
        regime=dict.fromkeys(DAYS, "bullish"),
        vix=pd.Series(15.0, index=idx),
        nifty=nifty,
    )


def month_ends() -> list[date]:
    last: dict[tuple[int, int], date] = {}
    for d in DAYS:
        last[(d.year, d.month)] = d
    return sorted(last.values())


def test_rows_are_top_k_universe_members_with_all_features() -> None:
    ds = build_dataset(inputs(members={"A", "B", "C", "D"}), P, top_k=3)
    first = ds[ds["as_of"] == ds["as_of"].min()]
    assert list(first.sort_values("momentum_rank")["symbol"]) == ["A", "B", "C"]
    assert "E" not in set(ds["symbol"])  # never in the universe
    assert set(FEATURES) <= set(ds.columns)
    assert ds["as_of"].isin(month_ends()).all()


def test_label_uses_next_fill_opens_and_is_demeaned() -> None:
    inp = inputs()
    ds = build_dataset(inp, P, top_k=5)
    row = ds[(ds["symbol"] == "A")].iloc[0]
    t = row["as_of"]
    ends = month_ends()
    t2 = ends[ends.index(t) + 1]
    fill = DAYS[DAYS.index(t) + 1]
    fill2 = DAYS[DAYS.index(t2) + 1]
    expected = inp.opens.loc[fill2, "A"] / inp.opens.loc[fill, "A"] - 1
    assert row["fwd_return"] == pytest.approx(expected)
    same = ds[ds["as_of"] == t]
    assert same["label"].median() == pytest.approx(0.0)
    assert row["label"] == pytest.approx(expected - same["fwd_return"].median())


def test_last_month_has_no_label() -> None:
    ds = build_dataset(inputs(), P, top_k=5)
    last = ds[ds["as_of"] == ds["as_of"].max()]
    assert last["label"].isna().all() and last["fwd_return"].isna().all()


def test_delisted_stock_exits_at_its_last_close() -> None:
    inp = inputs()
    t_index = DAYS.index(month_ends()[3]) + 5  # A stops trading a week into a month
    inp.closes.loc[DAYS[t_index] :, "A"] = np.nan
    inp.opens.loc[DAYS[t_index] :, "A"] = np.nan
    ds = build_dataset(inp, P, top_k=5)
    row = ds[(ds["symbol"] == "A") & (ds["as_of"] == month_ends()[3])].iloc[0]
    fill = DAYS[DAYS.index(month_ends()[3]) + 1]
    last_close = inp.closes.loc[DAYS[t_index - 1], "A"]
    assert row["fwd_return"] == pytest.approx(last_close / inp.opens.loc[fill, "A"] - 1)


def test_features_use_no_future_data() -> None:
    base = inputs()
    ds = build_dataset(base, P, top_k=5)
    t = month_ends()[6]
    later = base.closes.copy()
    later.loc[later.index > t] *= 3.0  # rewrite the future
    ds2 = build_dataset(inputs(closes=later), P, top_k=5)
    a = ds[ds["as_of"] == t].set_index("symbol")[list(FEATURES)]
    b = ds2[ds2["as_of"] == t].set_index("symbol")[list(FEATURES)]
    pd.testing.assert_frame_equal(a, b)


def test_market_features_and_rank_change() -> None:
    ds = build_dataset(inputs(), P, top_k=5)
    row = ds.dropna(subset=["rank_change", "breadth_200"]).iloc[0]  # after 200 days
    assert row["regime_code"] == 2 and row["vix"] == 15.0
    assert 0.0 <= row["breadth_200"] <= 1.0
    assert row["rank_change"] == 0  # ranks are stable for steady growth
    assert not math.isnan(row["beta_126"])


def test_beta_matches_a_direct_calculation() -> None:
    inp = inputs()
    noisy = inp.closes.copy()
    noisy["A"] = inp.nifty * 0.5 * 2.0  # moves exactly with Nifty: beta 1
    ds = build_dataset(inputs(closes=noisy), P, top_k=5)
    beta = ds[ds["symbol"] == "A"]["beta_126"].dropna()
    assert not beta.empty and beta.iloc[-1] == pytest.approx(1.0)
