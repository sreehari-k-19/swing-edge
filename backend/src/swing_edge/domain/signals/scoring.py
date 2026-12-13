"""Gate 5: score and rank (spec: strategy engine, Gate 5). Pure.

Weights are the spec's: technical quality 45%, relative strength 20%, fundamentals 20%,
sentiment and smart money 15%. Each part is scored 0-100; a part with no data (e.g.
fundamentals in the backtest, ADR 0003) is left out and the others scale up in proportion.

The spec gives only the weights. Every sub-score is a straight line between two points
in `ScoreSettings`, marked ASSUMPTION; weights change only after a quarterly review.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from statistics import mean

from swing_edge.domain.market.fundamentals import FundamentalsSnapshot
from swing_edge.domain.signals.models import Signal

WEIGHTS: Mapping[str, float] = {
    "technical": 45.0,
    "relative_strength": 20.0,
    "fundamentals": 20.0,
    "smart_money": 15.0,
}
TOP_N = 5  # spec: the top 3 to 5 go to the risk engine


@dataclass(frozen=True, slots=True)
class ScoreSettings:
    """(worst, best) points for each straight-line sub-score. ASSUMPTIONS, confirmed 2026-12-12."""

    trend_dist_sma200: tuple[float, float] = (0.0, 0.20)  # further above the 200 DMA = stronger
    entry_dist_sma20: tuple[float, float] = (0.05, 0.0)  # close near the 20 DMA = not chasing
    volume_ratio: tuple[float, float] = (0.8, 2.0)  # trigger-day volume vs 20-day average
    atr_pct: tuple[float, float] = (0.05, 0.015)  # calmer stock = cleaner stop
    excess_return_63: tuple[float, float] = (-0.10, 0.20)  # 3-month return minus Nifty's
    roe_pct: tuple[float, float] = (12.0, 30.0)
    growth_pct: tuple[float, float] = (0.0, 30.0)
    debt_to_equity: tuple[float, float] = (1.0, 0.0)
    delivery_ratio: tuple[float, float] = (0.8, 1.5)  # delivery % vs its 20-day average


@dataclass(frozen=True, slots=True)
class ScoreInputs:
    """Context beyond the signal's own features. None = not available."""

    nifty_ret_63: float | None = None
    fundamentals: FundamentalsSnapshot | None = None
    delivery_ratio: float | None = None


def scale(value: float, points: tuple[float, float]) -> float:
    """0 at the worst point, 100 at the best, straight line between, clamped."""
    worst, best = points
    share = (value - worst) / (best - worst)
    return 100.0 * min(1.0, max(0.0, share))


def component_scores(
    features: Mapping[str, float], inputs: ScoreInputs, s: ScoreSettings
) -> dict[str, float | None]:
    """0-100 per part of `WEIGHTS`, or None when the part has no data."""
    technical = mean(
        [
            scale(features["dist_sma200"], s.trend_dist_sma200),
            scale(max(features["dist_sma20"], 0.0), s.entry_dist_sma20),
            scale(features["volume_ratio"], s.volume_ratio),
            scale(features["atr_pct"], s.atr_pct),
        ]
    )
    relative = (
        None
        if inputs.nifty_ret_63 is None
        else scale(features["ret_63"] - inputs.nifty_ret_63, s.excess_return_63)
    )
    smart = (
        None if inputs.delivery_ratio is None else scale(inputs.delivery_ratio, s.delivery_ratio)
    )
    return {
        "technical": technical,
        "relative_strength": relative,
        "fundamentals": _fundamentals_score(inputs.fundamentals, s),
        "smart_money": smart,
    }


def total_score(components: Mapping[str, float | None]) -> float:
    """Weighted mean of the parts that have data (weights rescaled to sum to 100%)."""
    present = {k: v for k, v in components.items() if v is not None}
    weight = sum(WEIGHTS[k] for k in present)
    if weight == 0:
        return 0.0
    return round(sum(WEIGHTS[k] * v for k, v in present.items()) / weight, 2)


def score_signal(signal: Signal, inputs: ScoreInputs, s: ScoreSettings) -> Signal:
    """The signal with its Gate 5 score set."""
    return replace(signal, score=total_score(component_scores(signal.features, inputs, s)))


def rank_signals(signals: Sequence[Signal], top_n: int = TOP_N) -> list[Signal]:
    """Highest score first (ties by symbol), at most `top_n`."""
    return sorted(signals, key=lambda sig: (-sig.score, sig.symbol))[:top_n]


def _fundamentals_score(f: FundamentalsSnapshot | None, s: ScoreSettings) -> float | None:
    if f is None:
        return None
    parts = [
        scale(v, pts)
        for v, pts in (
            (f.roe_pct, s.roe_pct),
            (f.sales_growth_pct, s.growth_pct),
            (f.profit_growth_pct, s.growth_pct),
            (f.debt_to_equity, s.debt_to_equity),
        )
        if v is not None
    ]
    return mean(parts) if parts else None
