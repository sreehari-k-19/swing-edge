"""Exit and stop study (user decision 2026-12-12): logged research variants, one change at a time.

Every variant counts toward the overfitting guard. Nothing here changes live rules; a variant
can only be adopted after a walk-forward test and the user's approval.
"""

from dataclasses import dataclass, replace
from decimal import Decimal

from swing_edge.application.backtest.engine import (
    BacktestConfig,
    BacktestData,
    BacktestResult,
    ExitMode,
    run_backtest,
)
from swing_edge.domain.journal.stats import PerformanceStats, r_stats

NO_TIME_STOP = 10_000  # days; effectively off (max hold still applies)
TRAIL_MAX_HOLD = 40  # a trailing exit needs room to run


@dataclass(frozen=True, slots=True)
class StudyRow:
    name: str
    stats: PerformanceStats
    expectancy_before_costs: float
    stop_rate: float  # share of trades closed by the initial stop


def study_configs(base: BacktestConfig) -> dict[str, BacktestConfig]:
    """V0-V6: base, wide stops, partial + trail, longer/no time stop, and one combination."""
    risk = base.risk
    wide3 = replace(risk, use_swing_low=False, atr_stop_mult=Decimal(3))
    partial = ExitMode.PARTIAL_TRAIL
    return {
        "V0 base (spec)": base,
        "V1 stop 2.5xATR": replace(
            base, risk=replace(risk, use_swing_low=False, atr_stop_mult=Decimal("2.5"))
        ),
        "V2 stop 3xATR": replace(base, risk=wide3),
        "V3 half@2R + trail": replace(base, exit_mode=partial, max_hold_days=TRAIL_MAX_HOLD),
        "V4 time stop 10d": replace(base, risk=replace(risk, time_stop_days=10)),
        "V5 no time stop": replace(base, risk=replace(risk, time_stop_days=NO_TIME_STOP)),
        "V6 V2+V3+V5": replace(
            base,
            risk=replace(wide3, time_stop_days=NO_TIME_STOP),
            exit_mode=partial,
            max_hold_days=TRAIL_MAX_HOLD,
        ),
    }


def run_study(data: BacktestData, base: BacktestConfig) -> list[StudyRow]:
    return [_row(name, run_backtest(data, cfg)) for name, cfg in study_configs(base).items()]


def _row(name: str, result: BacktestResult) -> StudyRow:
    trades = [t.trade for t in result.trades]
    rs = [float(t.r_multiple or 0) for t in trades]
    gross = [r + float(t.costs / t.initial_risk) for r, t in zip(rs, trades, strict=True)]
    stops = sum(1 for t in trades if t.exit_reason is not None and t.exit_reason.value == "stop")
    return StudyRow(
        name,
        r_stats(rs, result.equity),
        sum(gross) / len(gross) if gross else 0.0,
        stops / len(trades) if trades else 0.0,
    )
