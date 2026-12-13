"""Build `BacktestData` from the stores: adjusted bars, indicators, triggers, filters."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.application.ports.repositories import (
    BanRepository,
    EventRepository,
    IndexRepository,
    PriceRepository,
    UniverseRepository,
)
from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.core.log import get_logger
from swing_edge.domain.market.indicators import RETURN_3M_DAYS, add_indicators
from swing_edge.domain.market.models import NIFTY_50
from swing_edge.domain.signals.rs_leader import RSParams, rs_leader_panel, tight_range
from swing_edge.domain.signals.setups import SetupParams, detect, setup_of
from swing_edge.domain.signals.trend_pullback import DEFAULT_PARAMS

# Calendar days of history before `start`, so the 200-day average is ready on day one.
WARM_UP = timedelta(days=420)
# Events dated shortly after `end` can still block signals near the end of the range.
EVENT_LOOKAHEAD = timedelta(days=30)

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Stores:
    prices: PriceRepository
    universe: UniverseRepository
    indices: IndexRepository
    events: EventRepository
    bans: BanRepository


def prepare_backtest_data(
    stores: Stores, start: date, end: date, params: SetupParams = DEFAULT_PARAMS
) -> BacktestData:
    days = sorted(stores.prices.trade_dates(start, end))
    members = stores.universe.members_between(start, end)
    symbols = sorted(set().union(*members.values())) if members else []
    bars: dict[str, pd.DataFrame] = {}
    for symbol in symbols:
        frame = _indicator_frame(stores.prices, symbol, start - WARM_UP, end)
        if frame is not None:
            bars[symbol] = frame
    nifty = _nifty_returns(stores.indices, start, end)
    triggers = compute_triggers(bars, start, end, params, universe=members, nifty_ret=nifty)
    log.info(
        "backtest_data",
        days=len(days),
        symbols=len(bars),
        triggers=sum(map(len, triggers.values())),
    )
    return BacktestData(
        days=days,
        bars=bars,
        triggers=triggers,
        universe=members,
        regime=regime_history(stores.indices, start, end).by_day,
        bans=stores.bans.bans_between(start, end),
        events=stores.events.events_between(start, end + EVENT_LOOKAHEAD),
        nifty_ret_63=nifty,
        setup=setup_of(params),
    )


def compute_triggers(
    bars: Mapping[str, pd.DataFrame],
    start: date,
    end: date,
    params: SetupParams,
    *,
    universe: Mapping[date, frozenset[str]] | None = None,
    nifty_ret: Mapping[date, float] | None = None,
) -> dict[date, list[str]]:
    """Setup trigger days per date for one parameter set (cheap; bars are reused)."""
    if isinstance(params, RSParams):
        return _rs_triggers(
            bars, start, end, params, universe=universe or {}, nifty_ret=nifty_ret or {}
        )
    triggers: dict[date, list[str]] = defaultdict(list)
    for symbol, frame in bars.items():
        hits = detect(frame, params)
        for day in frame.index[hits.to_numpy()]:
            if start <= day <= end:
                triggers[day].append(symbol)
    return dict(triggers)


def _rs_triggers(
    bars: Mapping[str, pd.DataFrame],
    start: date,
    end: date,
    params: RSParams,
    *,
    universe: Mapping[date, frozenset[str]],
    nifty_ret: Mapping[date, float],
) -> dict[date, list[str]]:
    returns = pd.DataFrame({s: f["ret_63"] for s, f in bars.items()})
    tight = pd.DataFrame({s: tight_range(f, params) for s, f in bars.items()})
    days = [d for d in returns.index if start <= d <= end]
    panel = rs_leader_panel(returns.loc[days], tight.loc[days], universe, nifty_ret, params)
    triggers: dict[date, list[str]] = {}
    for day, row in panel.iterrows():
        hits = [str(s) for s, flag in row.items() if flag]
        if hits:
            triggers[day] = hits  # type: ignore[index]
    return triggers


def _indicator_frame(
    prices: PriceRepository, symbol: str, start: date, end: date
) -> pd.DataFrame | None:
    candles = prices.get_candles(symbol, start, end, adjusted=True)
    if not candles:
        return None
    frame = pd.DataFrame(
        [(c.trade_date, c.open, c.high, c.low, c.close, float(c.volume)) for c in candles],
        columns=["date", "open", "high", "low", "close", "volume"],
    ).set_index("date")
    return add_indicators(frame)


def _nifty_returns(indices: IndexRepository, start: date, end: date) -> dict[date, float]:
    bars = indices.get_bars(NIFTY_50, start - WARM_UP, end)
    days = [b.trade_date for b in bars]
    closes = pd.Series([b.close for b in bars], index=days, dtype=float)
    returns = closes.pct_change(RETURN_3M_DAYS, fill_method=None).tolist()
    return {
        d: float(r) for d, r in zip(days, returns, strict=True) if start <= d <= end and pd.notna(r)
    }
