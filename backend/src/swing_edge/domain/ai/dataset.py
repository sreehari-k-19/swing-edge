"""Month-end training rows for the momentum re-ranker (Phase 2 AI plan, section 3). Pure.

One row per stock in the momentum top K at each month-end close T. Features use data up
to T's close only. The label is the stock's return from the next open after T (the
card's fill) to the next open after the following month-end (the next card's fill),
minus the median return of that month's top K: the same timing as the real card.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from swing_edge.domain.portfolio.momentum import MomentumParams, momentum_scores, month_ends

TOP_K = 40  # plan: the re-ranker reorders the momentum top 40
YEAR = 252  # trading days
QUARTER = 63
VOL_WINDOW = 60
BETA_WINDOW = 126
TURNOVER_WINDOW = 20
REGIME_CODES = {"bearish": 0, "neutral": 1, "bullish": 2}

FEATURES = (
    "mom_6_1",
    "mom_12_1",
    "ret_3m",
    "rank_change",
    "dist_dma50",
    "dist_dma200",
    "dist_high_52w",
    "vol_60",
    "maxdd_6m",
    "beta_126",
    "log_turnover_20",
    "regime_code",
    "vix",
    "breadth_200",
)


@dataclass(frozen=True, slots=True)
class DatasetInputs:
    """Daily panels indexed by trading date, one column per symbol."""

    closes: pd.DataFrame  # split-adjusted
    opens: pd.DataFrame  # split-adjusted
    turnover: pd.DataFrame  # rupees traded (raw)
    universe: Mapping[date, frozenset[str]]
    regime: Mapping[date, str | None]
    vix: pd.Series
    nifty: pd.Series  # Nifty 50 closes


def build_dataset(
    inputs: DatasetInputs, params: MomentumParams, top_k: int = TOP_K
) -> pd.DataFrame:
    """Rows: as_of, symbol, momentum_rank, FEATURES..., fwd_return, label (NaN at the end)."""
    panels = stock_feature_panels(inputs, params)
    breadth = _breadth(inputs)
    days = list(inputs.closes.index)
    ends = [d for d in month_ends(days) if d in inputs.universe]
    rows: list[dict[str, object]] = []
    previous_rank: dict[str, int] = {}
    for i, t in enumerate(ends):
        ranks = _ranks(panels["mom_6_1"].loc[[t]].iloc[0], inputs.universe[t])
        picks = [s for s, r in ranks.items() if r <= top_k]
        fwd = _forward_returns(inputs, days, t, ends[i + 1] if i + 1 < len(ends) else None, picks)
        for s in picks:
            row: dict[str, object] = {"as_of": t, "symbol": s, "momentum_rank": ranks[s]}
            row |= {name: _num(panels[name].at[t, s]) for name in STOCK_FEATURES}
            row["rank_change"] = (
                float(previous_rank[s] - ranks[s]) if s in previous_rank else np.nan
            )
            row |= _market_row(inputs, breadth, t)
            row["fwd_return"] = fwd.get(s, np.nan)
            rows.append(row)
        previous_rank = ranks
    frame = pd.DataFrame(
        rows, columns=["as_of", "symbol", "momentum_rank", *FEATURES, "fwd_return"]
    )
    median = frame.groupby("as_of")["fwd_return"].transform("median")
    frame["label"] = frame["fwd_return"] - median
    return frame


STOCK_FEATURES = (
    "mom_6_1",
    "mom_12_1",
    "ret_3m",
    "dist_dma50",
    "dist_dma200",
    "dist_high_52w",
    "vol_60",
    "maxdd_6m",
    "beta_126",
    "log_turnover_20",
)


def stock_feature_panels(inputs: DatasetInputs, params: MomentumParams) -> dict[str, pd.DataFrame]:
    """Per-stock feature panels (date x symbol), data up to each close only. Shared with the lab."""
    c = inputs.closes
    rets = c.pct_change(fill_method=None)
    nifty_rets = inputs.nifty.reindex(c.index).pct_change(fill_method=None)
    running_dd = c / c.rolling(params.lookback, min_periods=1).max() - 1
    beta = _rolling_beta(rets, nifty_rets, BETA_WINDOW)
    return {
        "mom_6_1": momentum_scores(c, params),
        "mom_12_1": c.shift(params.skip) / c.shift(YEAR) - 1,
        "ret_3m": c / c.shift(QUARTER) - 1,
        "dist_dma50": c / c.rolling(50).mean() - 1,
        "dist_dma200": c / c.rolling(200).mean() - 1,
        "dist_high_52w": c / c.rolling(YEAR).max() - 1,
        "vol_60": rets.rolling(VOL_WINDOW).std() * np.sqrt(YEAR),
        "maxdd_6m": running_dd.rolling(params.lookback).min(),
        "beta_126": beta,
        "log_turnover_20": np.log10(inputs.turnover.rolling(TURNOVER_WINDOW).mean()),
    }


def _rolling_beta(rets: pd.DataFrame, market: pd.Series, window: int) -> pd.DataFrame:
    """Beta of each column to `market` over a rolling window: cov(r, m) / var(m)."""
    mean_r = rets.rolling(window).mean()
    mean_m = market.rolling(window).mean()
    cov = rets.mul(market, axis=0).rolling(window).mean() - mean_r.mul(mean_m, axis=0)
    var = market.rolling(window).var(ddof=0)
    return cov.div(var, axis=0)


def _breadth(inputs: DatasetInputs) -> pd.Series:
    """Share of universe stocks above their 200-day average, per day."""
    above = inputs.closes > inputs.closes.rolling(200).mean()
    valid = inputs.closes.rolling(200).mean().notna()
    out = {}
    for day in inputs.closes.index:
        members = [s for s in inputs.universe.get(day, frozenset()) if s in above.columns]
        known = valid.loc[day, members]
        out[day] = float(above.loc[day, members][known].mean()) if known.any() else np.nan
    return pd.Series(out, dtype=float)


def _ranks(scores: pd.Series, members: frozenset[str]) -> dict[str, int]:
    eligible = scores[[s for s in scores.index if s in members]].dropna()
    order = eligible.sort_values(ascending=False, kind="stable").index
    return {str(s): i + 1 for i, s in enumerate(order)}


def _market_row(inputs: DatasetInputs, breadth: pd.Series, t: date) -> dict[str, object]:
    regime = inputs.regime.get(t)
    return {
        "regime_code": float(REGIME_CODES[regime]) if regime in REGIME_CODES else np.nan,
        "vix": float(inputs.vix.get(t, np.nan)),
        "breadth_200": float(breadth.get(t, np.nan)),
    }


def _forward_returns(
    inputs: DatasetInputs, days: list[date], t: date, t_next: date | None, picks: list[str]
) -> dict[str, float]:
    """Open of the fill after `t` to the open of the fill after `t_next`.

    A stock that stops trading in between exits at its last close (as in the backtest).
    """
    fill = _next_day(days, t)
    fill_next = _next_day(days, t_next) if t_next is not None else None
    if fill is None or fill_next is None:
        return {}
    out: dict[str, float] = {}
    for s in picks:
        entry = _num(inputs.opens.at[fill, s])
        exit_price = _num(inputs.opens.at[fill_next, s])
        if np.isnan(exit_price):
            history = inputs.closes.loc[:fill_next, s].dropna()
            exit_price = _num(history.iloc[-1]) if not history.empty else np.nan
        if entry > 0 and not np.isnan(exit_price):  # NaN entry fails `> 0`
            out[s] = exit_price / entry - 1
    return out


def _num(value: object) -> float:
    """A pandas cell as float; NaN when missing or not a number."""
    try:
        return float(value)  # type: ignore[arg-type]  # pandas cells are loosely typed
    except (TypeError, ValueError):
        return float("nan")


def _next_day(days: list[date], day: date) -> date | None:
    i = days.index(day) + 1
    return days[i] if i < len(days) else None
