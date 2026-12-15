"""Turn the momentum backtest data into v3 inputs: leaders, triggers, bans, sectors."""

from collections.abc import Mapping
from datetime import date

import pandas as pd

from swing_edge.application.backtest.chance import ChanceData
from swing_edge.application.backtest.engine import BacktestData
from swing_edge.domain.chance.spec import ChanceSpec, Trigger
from swing_edge.domain.chance.triggers import (
    breakout_volume_days,
    leader_mask,
    pullback_turn_days,
)
from swing_edge.domain.portfolio.momentum import momentum_scores


def leader_scores(data: BacktestData) -> pd.DataFrame:
    """v2's 6-1 momentum score per date x symbol; NaN outside that day's universe."""
    closes = pd.DataFrame({s: f["close"] for s, f in data.bars.items()}).sort_index()
    scores = momentum_scores(closes)
    member = pd.DataFrame(False, index=scores.index, columns=scores.columns)
    known = set(member.columns)
    for day in member.index:
        member.loc[day, list(data.universe.get(day, frozenset()) & known)] = True
    return scores.where(member)


def trigger_panel(data: BacktestData, spec: ChanceSpec) -> pd.DataFrame:
    """True where a stock fires any of the spec's triggers at that close."""
    hits: dict[str, pd.Series] = {}
    for symbol, frame in data.bars.items():
        fired = pd.Series(False, index=frame.index)
        if Trigger.BREAKOUT in spec.triggers:
            fired |= breakout_volume_days(frame, spec.breakout())
        if Trigger.PULLBACK in spec.triggers:
            fired |= pullback_turn_days(frame, spec.pullback())
        hits[symbol] = fired
    return pd.DataFrame(hits).sort_index().eq(True)  # missing day = no trigger


def ranked_triggers(scores: pd.DataFrame, fired: pd.DataFrame, top_k: int) -> dict[date, list[str]]:
    """Leaders that fired, best momentum first, per day."""
    fired = fired.reindex(index=scores.index, columns=scores.columns, fill_value=False)
    both = leader_mask(scores, top_k) & fired
    out: dict[date, list[str]] = {}
    names = [str(c) for c in scores.columns]
    for day, hit, row in zip(scores.index, both.to_numpy(), scores.to_numpy(), strict=True):
        picked = [(-float(row[i]), names[i]) for i in hit.nonzero()[0]]
        if picked:
            out[day] = [name for _, name in sorted(picked)]
    return out


def chance_data_for(
    data: BacktestData,
    spec: ChanceSpec,
    scores: pd.DataFrame,
    sectors: Mapping[str, str],
) -> ChanceData:
    """Everything the v3 backtester needs for one spec. F&O ban stocks are never bought."""
    return ChanceData(
        days=data.days,
        bars=data.bars,
        triggers=ranked_triggers(scores, trigger_panel(data, spec), spec.top_k),
        regime=data.regime,
        no_buy=data.bans,
        sectors=sectors,
    )
