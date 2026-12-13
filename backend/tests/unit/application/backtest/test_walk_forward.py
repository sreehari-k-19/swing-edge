from datetime import date, timedelta

from swing_edge.application.backtest.engine import BacktestConfig, BacktestData
from swing_edge.application.backtest.walk_forward import (
    Variant,
    _windows,
    run_variant,
    stability,
    stability_variants,
    walk_forward,
)
from swing_edge.domain.market.models import Regime
from swing_edge.domain.signals.breakout import BreakoutParams
from swing_edge.domain.signals.rs_leader import RSParams
from swing_edge.domain.signals.trend_pullback import DEFAULT_PARAMS
from tests.unit.application.backtest.test_engine import bars

DAYS = [date(2018, 1, 1) + timedelta(days=i) for i in range(5 * 365)]


def data() -> BacktestData:
    return BacktestData(
        days=DAYS,
        bars={"ABC": bars({})},
        triggers={},
        universe={d: frozenset({"ABC"}) for d in DAYS},
        regime=dict.fromkeys(DAYS, Regime.BULLISH),
    )


def test_windows_train_3_test_1_roll() -> None:
    windows = _windows(DAYS)
    assert [(tr[0].year, tr[-1].year, te[0].year) for tr, te in windows] == [
        (2018, 2020, 2021),
        (2019, 2021, 2022),
    ]


def test_stability_variants_one_change_each() -> None:
    variants = stability_variants()
    names = [v.name for v in variants]
    assert names[0] == "base" and "rsi_high -20%" not in names  # 40 would equal rsi_low
    assert len(variants) == 8
    days_up = next(v for v in variants if v.name == "pullback_days +20%")
    assert days_up.params.pullback_days == 6
    assert all(v.params.rsi_low < v.params.rsi_high for v in variants)


def test_walk_forward_and_stability_run() -> None:
    variants = [Variant("base", DEFAULT_PARAMS)]
    result = walk_forward(data(), BacktestConfig(), variants)
    assert len(result.windows) == 2 and result.windows[0].chosen == "base"
    assert result.variants_tried == 1 and result.stats().trades == 0
    assert stability(data(), BacktestConfig(), variants)["base"].trades == 0
    assert run_variant(data(), variants[0], BacktestConfig(), []).trades == ()


def test_breakout_variants() -> None:
    names = [v.name for v in stability_variants(BreakoutParams())]
    assert names == [
        "base",
        "lookback -20%",
        "lookback +20%",
        "volume_mult -20%",
        "volume_mult +20%",
        "range_atr -20%",
        "range_atr +20%",
    ]


def test_rs_variants() -> None:
    names = [v.name for v in stability_variants(RSParams())]
    assert names == ["base", "top_pct -20%", "top_pct +20%", "range_atr -20%", "range_atr +20%"]
