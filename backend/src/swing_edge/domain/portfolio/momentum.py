"""v2 strategy: monthly 6-1 momentum ranking (ADR 0005). Pure.

Score on day T = close(T - SKIP) / close(T - LOOKBACK) - 1: the 6-month return without the
latest month (short-term reversal is excluded). Rebalance on each month's last trading day.
"""

from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import date

import pandas as pd

LOOKBACK = 126  # ~6 months of trading days
SKIP = 21  # ~1 month
TOP_N = 20  # proposal: hold 15-20
BUFFER_RANK = 30  # a held stock is sold only when it falls below this rank


@dataclass(frozen=True, slots=True)
class MomentumParams:
    lookback: int = LOOKBACK
    skip: int = SKIP
    top_n: int = TOP_N
    buffer_rank: int = BUFFER_RANK


DEFAULT_MOMENTUM = MomentumParams()


def momentum_scores(
    closes: pd.DataFrame, params: MomentumParams = DEFAULT_MOMENTUM
) -> pd.DataFrame:
    """Score per date x symbol from adjusted closes; NaN until enough history."""
    return closes.shift(params.skip) / closes.shift(params.lookback) - 1


def risk_adjusted_scores(
    closes: pd.DataFrame, params: MomentumParams = DEFAULT_MOMENTUM
) -> pd.DataFrame:
    """v2.1 step 3: 6-1 return divided by the daily-return volatility over the lookback."""
    returns = closes.pct_change(fill_method=None)
    vol = returns.rolling(params.lookback, min_periods=params.lookback // 2).std()
    return momentum_scores(closes, params) / vol.where(vol > 0)


def _capped(order: Sequence[str], sectors: Mapping[str, str], limit: int | None) -> list[str]:
    """`order` without the names beyond `limit` per known sector (best ranked stay)."""
    if limit is None:
        return list(order)
    seen: dict[str, int] = {}
    out = []
    for s in order:
        sector = sectors.get(s)
        if sector is not None:
            seen[sector] = seen.get(sector, 0) + 1
            if seen[sector] > limit:
                continue
        out.append(s)
    return out


def select_portfolio(
    scores: pd.Series,
    eligible: Set[str],
    held: Set[str],
    params: MomentumParams,
    *,
    allow_new: bool = True,
    no_new: Set[str] = frozenset(),
    sectors: Mapping[str, str] | None = None,
    max_per_sector: int | None = None,
) -> list[str]:
    """Target holdings: keep held stocks ranked within the buffer, fill up to top_n.

    `allow_new=False` (weak market) keeps qualifying holdings but buys nothing new.
    `no_new` (e.g. NSE ASM/GSM surveillance) may be kept if held, never newly bought.
    """
    ranked = scores[[s for s in scores.index if s in eligible]].dropna()
    order = list(ranked.sort_values(ascending=False).index)
    rank = {s: i + 1 for i, s in enumerate(order)}
    keep = [s for s in order if s in held and rank[s] <= params.buffer_rank]
    labels = sectors or {}
    keep = _capped(keep, labels, max_per_sector)[: params.top_n]
    if not allow_new:
        return keep
    target = list(keep)
    for s in order:
        if len(target) >= params.top_n:
            break
        full = len(_capped([*target, s], labels, max_per_sector)) == len(target)
        if s not in target and s not in no_new and not full:
            target.append(s)
    return target


def month_ends(days: Iterable[date]) -> list[date]:
    """The last trading day of each month present in `days`."""
    last: dict[tuple[int, int], date] = {}
    for d in sorted(days):
        last[(d.year, d.month)] = d
    return sorted(last.values())


def is_weak_market(regime_value: str | None) -> bool:
    """No new buys when the regime is bearish or unknown (Nifty < 200 DMA or VIX > 24)."""
    return regime_value in (None, "bearish")


def rebalance_days(days: Sequence[date]) -> list[date]:
    return month_ends(days)
