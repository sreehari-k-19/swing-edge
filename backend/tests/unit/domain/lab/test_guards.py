from dataclasses import replace
from datetime import date, timedelta

import pandas as pd

from swing_edge.domain.lab.score import (
    PUMP_LOOKBACK,
    guard_days,
    pump_flags,
)
from swing_edge.domain.lab.spec import (
    Filter,
    MarketGuard,
    momentum_v2_spec,
    spec_from_dict,
    spec_hash,
    spec_to_dict,
)
from tests.unit.domain.lab.test_score import DAYS, lab_inputs

D = [date(2026, 1, 1) + timedelta(days=i) for i in range(60)]


def frames(jump_day: int, delivery: float) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    closes = pd.DataFrame({"P": 100.0, "Q": 100.0}, index=D)
    volumes = pd.DataFrame({"P": 1000.0, "Q": 1000.0}, index=D)
    closes.loc[D[jump_day] :, "P"] = 115.0  # +15% in a day
    volumes.loc[D[jump_day], "P"] = 5000.0  # 5x volume
    pct = pd.DataFrame({"P": 60.0, "Q": 60.0}, index=D)
    pct.loc[D[jump_day], "P"] = delivery
    return closes, volumes, pct


def test_pump_needs_all_three_signs_and_lasts_20_days() -> None:
    closes, volumes, pct = frames(30, delivery=15.0)
    flags = pump_flags(closes, volumes, pct)
    assert not flags.at[D[29], "P"] and flags.at[D[30], "P"]
    assert flags.at[D[30 + PUMP_LOOKBACK - 1], "P"] and not flags.at[D[30 + PUMP_LOOKBACK], "P"]
    assert not flags["Q"].any()
    high_delivery = pump_flags(*frames(30, delivery=70.0))  # a real buying day, not a pump
    assert not high_delivery["P"].any()
    no_data = pct.copy()
    no_data.loc[D[30], "P"] = float("nan")
    assert not pump_flags(closes, volumes, no_data)["P"].any()  # cannot be confirmed


def test_guard_days() -> None:
    inp = lab_inputs()
    assert guard_days(MarketGuard.NONE, inp) == frozenset()
    vix = pd.Series(15.0, index=pd.Index(DAYS))
    vix.loc[DAYS[100] :] = 20.0  # +33% jump
    spiky = replace(inp, base=replace(inp.base, vix=vix))
    days = guard_days(MarketGuard.VIX_RISING, spiky)
    assert DAYS[100] in days and DAYS[99] not in days and DAYS[115] not in days
    breadth = guard_days(MarketGuard.BREADTH, inp)
    assert breadth <= set(DAYS) and not (set(DAYS[:199]) & breadth)  # no 200-day data early


def test_spec_options_round_trip_and_hash() -> None:
    v2 = momentum_v2_spec()
    guarded = replace(v2, filters=(Filter.NO_PUMP,), market_guard=MarketGuard.BREADTH)
    assert spec_from_dict(spec_to_dict(guarded)) == guarded
    assert spec_hash(v2) == "8e8de0ebcdaa4701" != spec_hash(guarded)
