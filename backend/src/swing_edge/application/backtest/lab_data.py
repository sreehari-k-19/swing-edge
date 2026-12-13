"""Turn backtest data into lab inputs, so lab specs run on exactly the v2 data (ADR 0007)."""

import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.domain.ai.dataset import DatasetInputs
from swing_edge.domain.lab.score import LabInputs


def lab_inputs_from(
    data: BacktestData,
    *,
    vix: pd.Series | None = None,
    nifty: pd.Series | None = None,
    news_mood: pd.DataFrame | None = None,
    results_soon: pd.DataFrame | None = None,
) -> LabInputs:
    """Daily panels from the per-symbol bars the momentum backtest already loaded."""
    closes = pd.DataFrame({s: f["close"] for s, f in data.bars.items()}).sort_index()
    opens = pd.DataFrame({s: f["open"] for s, f in data.bars.items()}).reindex_like(closes)
    turnover = pd.DataFrame(
        {s: f["close"] * f["volume"] for s, f in data.bars.items() if "volume" in f}
    ).reindex_like(closes)
    base = DatasetInputs(
        closes=closes,
        opens=opens,
        turnover=turnover,
        universe=data.universe,
        regime={d: (r.value if r is not None else None) for d, r in data.regime.items()},
        vix=vix if vix is not None else pd.Series(dtype=float),
        nifty=nifty if nifty is not None else pd.Series(dtype=float),
    )
    return LabInputs(base, news_mood=news_mood, results_soon=results_soon)
