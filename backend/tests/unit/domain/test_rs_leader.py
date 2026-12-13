from datetime import date, timedelta

import pandas as pd

from swing_edge.domain.market.models import Regime
from swing_edge.domain.signals.models import SetupType
from swing_edge.domain.signals.rs_leader import RSParams, rs_leader_panel, tight_range
from swing_edge.domain.signals.setups import HOLD_DAYS, setup_allowed, setup_of

DAYS = [date(2024, 1, 1) + timedelta(days=i) for i in range(12)]
SYMBOLS = [f"S{i:02d}" for i in range(20)]


def panel(top_return: float = 0.50) -> tuple[pd.DataFrame, pd.DataFrame]:
    returns = pd.DataFrame({s: [0.01 * i] * len(DAYS) for i, s in enumerate(SYMBOLS)}, index=DAYS)
    returns["S19"] = top_return
    tight = pd.DataFrame(True, index=DAYS, columns=SYMBOLS)
    return returns, tight


def universe(symbols: list[str] = SYMBOLS) -> dict[date, frozenset[str]]:
    return {d: frozenset(symbols) for d in DAYS}


def test_top_10_percent_that_beat_nifty_with_cooldown() -> None:
    returns, tight = panel()
    hits = rs_leader_panel(returns, tight, universe(), dict.fromkeys(DAYS, 0.10))
    # Top 10% of 20 = S18 (0.18) and S19 (0.50); both beat Nifty's 10%.
    assert set(hits.columns[hits.iloc[0]]) == {"S18", "S19"}
    assert not hits.iloc[1:11].any().any()  # quiet for 10 bars after a signal
    assert hits.iloc[11]["S19"]  # still a leader: signals again


def test_must_beat_nifty_be_in_universe_and_tight() -> None:
    returns, tight = panel()
    assert not rs_leader_panel(returns, tight, universe(), dict.fromkeys(DAYS, 0.60)).any().any()
    smaller = universe([*SYMBOLS[:5], "S19"])  # S18 not in the universe; 6 stocks
    hits = rs_leader_panel(returns, tight, smaller, dict.fromkeys(DAYS, 0.0))
    assert set(hits.columns[hits.iloc[0]]) == {"S19"}
    tight["S19"] = False
    tight["S18"] = False
    assert not rs_leader_panel(returns, tight, universe(), dict.fromkeys(DAYS, 0.0)).iloc[0].any()


def test_tight_range() -> None:
    df = pd.DataFrame({"high": [101.0] * 6, "low": [99.0] * 6, "atr_14": [1.0] * 6}, index=DAYS[:6])
    assert tight_range(df).tolist() == [False] * 4 + [True, True]  # 2 <= 2.5
    assert not tight_range(df, RSParams(range_atr_mult=1.5)).any()


def test_registry() -> None:
    assert setup_of(RSParams()) is SetupType.RS_LEADER
    assert HOLD_DAYS[SetupType.RS_LEADER] == (10, 15)
    assert not setup_allowed(SetupType.RS_LEADER, Regime.NEUTRAL)
