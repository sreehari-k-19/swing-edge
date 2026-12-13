from swing_edge.application.backtest.engine import BacktestConfig, ExitMode
from swing_edge.application.backtest.study import run_study, study_configs
from tests.unit.application.backtest.test_engine import data


def test_seven_variants_one_change_each() -> None:
    configs = study_configs(BacktestConfig())
    assert list(configs) == [
        "V0 base (spec)",
        "V1 stop 2.5xATR",
        "V2 stop 3xATR",
        "V3 half@2R + trail",
        "V4 time stop 10d",
        "V5 no time stop",
        "V6 V2+V3+V5",
    ]
    assert not configs["V2 stop 3xATR"].risk.use_swing_low
    assert configs["V3 half@2R + trail"].exit_mode is ExitMode.PARTIAL_TRAIL
    assert configs["V6 V2+V3+V5"].risk.time_stop_days > 1000


def test_run_study_rows() -> None:
    path = {1: (100.5, 101.0, 100.0, 100.8), 3: (104.0, 110.0, 103.0, 109.0)}
    rows = run_study(data(path), BacktestConfig())
    base = rows[0]
    assert base.stats.trades == 1 and base.stop_rate == 0.0
    assert base.expectancy_before_costs > base.stats.expectancy_r  # costs make it worse
