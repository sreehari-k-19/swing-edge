"""v3 spec bounds, hash, variants and Gate v3."""

from dataclasses import replace
from decimal import Decimal

import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.chance.gate import edge_year_share, gate_v3
from swing_edge.domain.chance.spec import (
    Trigger,
    baseline_spec,
    spec_from_dict,
    spec_hash,
    spec_to_dict,
    spec_variants,
)
from swing_edge.domain.portfolio.stats import PortfolioStats


def test_round_trip_and_name_does_not_change_hash() -> None:
    spec = baseline_spec()
    again = spec_from_dict(spec_to_dict(spec))
    assert again == spec
    assert spec_hash(replace(spec, name="other", idea="x")) == spec_hash(spec)
    assert spec_hash(replace(spec, max_days=12)) != spec_hash(spec)


@pytest.mark.parametrize(
    "change",
    [{"stop_pct": "0.2"}, {"triggers": []}, {"extra": 1}, {"kind": "v2"}, {"top_k": 0}],
)
def test_invalid_specs_raise(change: dict[str, object]) -> None:
    with pytest.raises(InvalidModelError):
        spec_from_dict(spec_to_dict(baseline_spec()) | change)


def test_variants_move_each_setting_inside_bounds() -> None:
    out = spec_variants(baseline_spec())
    assert out["base"] == baseline_spec()
    assert out["stop -20%"].stop_pct == Decimal("0.08")
    assert out["days -20%"].max_days == 12  # 15 x 0.8; "+20%" clamps to 15 = base
    assert "days +20%" not in out and "goal -20%" not in out  # goal is fixed at 2R
    assert "lookback -20%" in out and "ma +20%" in out
    only = replace(baseline_spec(), triggers=(Trigger.BREAKOUT,))
    assert not any(k.startswith("ma ") for k in spec_variants(only))


def test_edge_years_and_gate() -> None:
    assert edge_year_share({2020: [1.0, -0.5], 2021: [], 2022: [-1.0]}) == pytest.approx(1 / 3)
    good = PortfolioStats(0.2, 0.15, 1.2, 0.2, 6, 7)
    v2 = PortfolioStats(0.17, 0.18, 0.9, 0.3, 6, 7)
    checks = gate_v3(good, v2, (0.2, 0.4), edge_share=0.7, stable=True)
    assert all(c.passed for c in checks)
    bad = gate_v3(v2, good, (0.5, 0.4), edge_share=0.5, stable=False)
    assert not any(c.passed for c in bad)
