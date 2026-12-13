"""Re-ranker settings, training targets and Gate AI-1 (Phase 2 AI plan, sections 3-4). Pure."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta

import pandas as pd

from swing_edge.domain.portfolio.stats import GateCheck, PortfolioStats

STABILITY_STEP = 0.20  # plan: stable at +/-20% on depth, learning rate and trees
# Drop the last 2 month-ends: the Dec label overlaps the test year (purge), Nov is the embargo.
PURGE = timedelta(days=61)
TRAIN_SPAN = timedelta(days=3 * 365)  # plan: train on 3 years

# Gate AI-1 (user approved 2026-12-13)
MIN_EXCESS_CAGR = 0.02  # vs plain momentum, out-of-sample, after costs
GUARD_EXCESS_CAGR = 0.03  # if more than GUARD_VARIANTS variants were tried
GUARD_VARIANTS = 20
MAX_MC_DD_WORSE = 0.03  # Monte Carlo 95% drawdown at most 3 points worse
MIN_BETTER_YEARS = 5  # of 8 test years


@dataclass(frozen=True, slots=True)
class RankerParams:
    """Shallow, strongly regularised gradient-boosted trees (plan section 3)."""

    max_depth: int = 3
    learning_rate: float = 0.05
    n_estimators: int = 200
    min_child_samples: int = 50
    subsample: float = 0.8
    colsample: float = 0.8
    reg_lambda: float = 5.0
    seed: int = 7


DEFAULT_RANKER = RankerParams()


def ranker_variants(base: RankerParams = DEFAULT_RANKER) -> dict[str, RankerParams]:
    """Base plus depth, learning rate and number of trees moved by -/+20% (one at a time)."""
    lo, hi = 1 - STABILITY_STEP, 1 + STABILITY_STEP
    return {
        "base": base,
        "depth -20%": replace(base, max_depth=max(1, round(base.max_depth * lo))),
        "depth +20%": replace(base, max_depth=round(base.max_depth * hi) + 1),
        "learning rate -20%": replace(base, learning_rate=base.learning_rate * lo),
        "learning rate +20%": replace(base, learning_rate=base.learning_rate * hi),
        "trees -20%": replace(base, n_estimators=round(base.n_estimators * lo)),
        "trees +20%": replace(base, n_estimators=round(base.n_estimators * hi)),
    }


def training_target(rows: pd.DataFrame) -> pd.Series:
    """Label as a 0..1 percentile within each month: robust to +150% / -80% outliers."""
    return rows.groupby("as_of")["label"].rank(pct=True)


def training_rows(dataset: pd.DataFrame, test_start: date) -> pd.DataFrame:
    """Labelled rows of the 3 years before `test_start`, minus the purge window."""
    as_of = dataset["as_of"]
    keep = (
        (as_of >= test_start - TRAIN_SPAN) & (as_of < test_start - PURGE) & dataset["label"].notna()
    )
    return dataset[keep]


def rerank_order(predictions: Mapping[str, float]) -> list[str]:
    """Symbols best first; ties keep the input (momentum) order."""
    return [s for s, _ in sorted(predictions.items(), key=lambda kv: -kv[1])]


def gate_ai1(
    rerank: PortfolioStats,
    plain: PortfolioStats,
    mc: tuple[float, float],
    better_years: tuple[int, int],
    *,
    stable: bool,
    variants_tried: int,
) -> list[GateCheck]:
    """Gate AI-1 checks; `mc` = (re-ranked, plain) 95% drawdowns, `better_years` = (n, of)."""
    need = GUARD_EXCESS_CAGR if variants_tried > GUARD_VARIANTS else MIN_EXCESS_CAGR
    excess = rerank.cagr - plain.cagr
    worse = mc[0] - mc[1]
    n, of = better_years
    return [
        GateCheck("excess_cagr_vs_momentum", excess, f">= {need:.0%}", excess >= need),
        GateCheck("sharpe", rerank.sharpe, f">= momentum {plain.sharpe:.2f}",
                  rerank.sharpe >= plain.sharpe),
        GateCheck("mc_drawdown_p95_worse_by", worse, f"<= {MAX_MC_DD_WORSE:.0%}",
                  worse <= MAX_MC_DD_WORSE),
        GateCheck("better_years", float(n), f">= {MIN_BETTER_YEARS} of {of}",
                  n >= MIN_BETTER_YEARS),
        GateCheck("stable_at_20pct", float(stable), "every variant beats momentum", stable),
    ]  # fmt: skip
