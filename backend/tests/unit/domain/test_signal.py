from datetime import date

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.market.models import Regime
from swing_edge.domain.signals.models import SetupType, Signal


def signal(**overrides: object) -> Signal:
    fields: dict[str, object] = {
        "symbol": "ABC",
        "as_of": date(2026, 12, 11),
        "setup": SetupType.TREND_PULLBACK,
        "regime": Regime.BULLISH,
        "close": 504.0,
        "score": 78.0,
    }
    fields.update(overrides)
    return Signal(**fields)  # type: ignore[arg-type]


def test_features_are_frozen_copy() -> None:
    source = {"rsi_14": 45.0}
    s = signal(features=source)
    source["rsi_14"] = 99.0
    assert s.features["rsi_14"] == 45.0
    with pytest.raises(TypeError):
        s.features["rsi_14"] = 1.0  # type: ignore[index]


@pytest.mark.parametrize("overrides", [{"score": -1.0}, {"score": 100.5}, {"close": 0.0}])
def test_invalid_signal(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidModelError):
        signal(**overrides)


@pytest.mark.parametrize("score", [0.0, 100.0])
def test_score_bounds_inclusive(score: float) -> None:
    assert signal(score=score).score == score
