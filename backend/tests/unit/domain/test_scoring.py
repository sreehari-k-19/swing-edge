from datetime import date

import pytest

from swing_edge.domain.market.fundamentals import FundamentalsSnapshot
from swing_edge.domain.market.models import Regime
from swing_edge.domain.signals.models import SetupType, Signal
from swing_edge.domain.signals.scoring import (
    ScoreInputs,
    ScoreSettings,
    component_scores,
    rank_signals,
    scale,
    score_signal,
    total_score,
)

S = ScoreSettings()
D = date(2026, 12, 11)
BEST = {
    "dist_sma200": 0.25,
    "dist_sma20": -0.01,
    "volume_ratio": 2.5,
    "atr_pct": 0.01,
    "ret_63": 0.30,
}
WORST = {
    "dist_sma200": 0.0,
    "dist_sma20": 0.06,
    "volume_ratio": 0.5,
    "atr_pct": 0.06,
    "ret_63": -0.2,
}


def signal(
    symbol: str = "ABC", features: dict[str, float] | None = None, score: float = 0.0
) -> Signal:
    return Signal(
        symbol, D, SetupType.TREND_PULLBACK, Regime.BULLISH, 100.0, score, features or BEST
    )


@pytest.mark.parametrize(
    ("value", "points", "expected"),
    [
        (0.1, (0.0, 0.2), 50.0),
        (-1.0, (0.0, 0.2), 0.0),
        (9.0, (0.0, 0.2), 100.0),
        (0.0325, (0.05, 0.015), 50.0),
    ],
)
def test_scale_both_directions(value: float, points: tuple[float, float], expected: float) -> None:
    assert scale(value, points) == pytest.approx(expected)


def test_best_and_worst_technical() -> None:
    assert component_scores(BEST, ScoreInputs(), S)["technical"] == 100.0
    assert component_scores(WORST, ScoreInputs(), S)["technical"] == 0.0


def test_missing_parts_are_none() -> None:
    parts = component_scores(BEST, ScoreInputs(), S)
    assert parts == {
        "technical": 100.0,
        "relative_strength": None,
        "fundamentals": None,
        "smart_money": None,
    }


def test_all_parts() -> None:
    f = FundamentalsSnapshot(
        "ABC",
        D,
        "yfinance",
        roe_pct=21.0,
        debt_to_equity=0.5,
        sales_growth_pct=15.0,
        profit_growth_pct=None,
    )
    parts = component_scores(
        BEST, ScoreInputs(nifty_ret_63=0.10, fundamentals=f, delivery_ratio=1.15), S
    )
    assert parts["relative_strength"] == pytest.approx(100.0)  # excess 20%
    assert parts["fundamentals"] == pytest.approx(50.0)  # mean of 50, 50, 50 (profit missing)
    assert parts["smart_money"] == pytest.approx(50.0)
    empty = FundamentalsSnapshot("ABC", D, "yfinance")
    assert component_scores(BEST, ScoreInputs(fundamentals=empty), S)["fundamentals"] is None


def test_weights_rescale_over_available_parts() -> None:
    # Only technical (45) and relative strength (20): (45*80 + 20*40) / 65
    assert total_score(
        {"technical": 80.0, "relative_strength": 40.0, "fundamentals": None, "smart_money": None}
    ) == pytest.approx(67.69, abs=0.01)
    full = {
        "technical": 100.0,
        "relative_strength": 0.0,
        "fundamentals": 50.0,
        "smart_money": 100.0,
    }
    assert total_score(full) == pytest.approx(70.0)  # 45 + 0 + 10 + 15
    assert total_score({"technical": None}) == 0.0


def test_score_signal_and_rank() -> None:
    scored = score_signal(signal(), ScoreInputs(), S)
    assert scored.score == 100.0
    ranked = rank_signals(
        [
            signal("B", score=50),
            signal("A", score=50),
            signal("C", score=90),
            signal("D", score=10),
        ],
        top_n=3,
    )
    assert [s.symbol for s in ranked] == ["C", "A", "B"]
