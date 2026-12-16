"""Prompt for an LLM that turns an idea into a lab spec (ADR 0007). Pure.

The model sees the idea, the catalogue, the limits and the RULES of earlier specs (so it
does not repeat them under a new name). It never sees test results or pass/fail: feeding
results back would turn the test years into training (user decision 2026-12-14).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from swing_edge.domain.lab.spec import (
    MAX_BLOCKS,
    MAX_BUFFER_RANK,
    MAX_HOLD_MONTHS,
    MAX_STOP_PCT,
    MAX_TOP_N,
    MIN_STOP_PCT,
    MIN_TOP_N,
    Block,
    Filter,
    GroupBy,
    MarketGuard,
    SizeMode,
    StrategySpec,
    WeightedBlock,
    spec_hash,
)

BLOCK_HELP = {
    Block.MOM_6_1: "6-month return, skipping the last month (momentum v2's score)",
    Block.MOM_12_1: "12-month return, skipping the last month",
    Block.RET_3M: "3-month return",
    Block.DIST_HIGH_52W: "close / 52-week high - 1 (0 = at the high, negative = below)",
    Block.DIST_DMA200: "close / 200-day average - 1 (trend strength)",
    Block.VOL_60: "yearly volatility, 60 days (a negative weight prefers calm stocks)",
    Block.MAXDD_6M: "worst drop from a high within 6 months (negative number)",
    Block.BETA_126: "beta to Nifty 50 over 6 months",
    Block.NEWS_MOOD_30D: "mean FinBERT mood of company filings, last 30 days (-1 to +1)",
    Block.ADX_14: "ADX, 14 days: how strong the trend is, 0-100 (says nothing about direction)",
    Block.OBV_TREND_60: "net volume flow over 60 days, share of volume (-1 selling, +1 buying)",
}
FILTER_HELP = {
    Filter.ABOVE_DMA200: "only stocks above their 200-day average",
    Filter.VOL_BELOW_80PCTL: "drop the most volatile 20% of the universe",
    Filter.NO_RESULTS_10D: "drop stocks with a known results date in the next 10 days",
    Filter.NO_PUMP: "drop stocks with a pump day (jump + volume burst + low delivery) in 20 days",
}
GUARD_HELP = {
    MarketGuard.NONE: "only the standard weak-market rule",
    MarketGuard.BREADTH: "no new buys while under half the stocks are above their 200-day average",
    MarketGuard.VIX_RISING: "also no new buys while India VIX is up more than 20% in 10 days",
}
GROUP_HELP = {
    GroupBy.NONE: "one set of block weights for all stocks (use 'blocks')",
    GroupBy.VOL_BUCKET: "separate weights for low / mid / high volatility stocks ('group_weights')",
    GroupBy.REGIME: "separate weights for bullish / neutral / bearish markets ('group_weights')",
}
MAX_TRIED = 40  # newest earlier specs shown; keeps the prompt short


@dataclass(frozen=True, slots=True)
class TriedSpec:
    """An earlier lab trial: its name and rules (None when the spec file was not saved)."""

    name: str
    spec: StrategySpec | None


def _weight(w: float) -> str:
    text = f"{w:+.2f}"
    return text[:-1] if text.endswith("0") else text


def _blocks(blocks: Sequence[WeightedBlock]) -> str:
    return ", ".join(f"{b.block.value} {_weight(b.weight)}" for b in blocks)


def rules_line(spec: StrategySpec) -> str:
    """One line with every rule of a spec (no name, idea or result)."""
    if spec.group_by is GroupBy.NONE:
        parts = [_blocks(spec.blocks)]
    else:
        groups = "; ".join(f"{g}: {_blocks(b)}" for g, b in spec.group_weights)
        parts = [f"by {spec.group_by.value} ({groups})"]
    if spec.filters:
        parts.append("filters: " + ", ".join(f.value for f in spec.filters))
    parts.append(f"top {spec.top_n}, sell below {spec.buffer_rank}")
    if spec.stop_pct is not None:
        parts.append(f"stop {spec.stop_pct:.0%}")
    if spec.target_pct is not None:
        parts.append(f"target {spec.target_pct:.0%}")
    if spec.hold_months != 1:
        parts.append(f"hold {spec.hold_months} months")
    if spec.rebalance_days is not None:
        parts.append(f"rebalance every {spec.rebalance_days} trading days")
    if spec.size_mode is not SizeMode.EQUAL:
        parts.append(f"size {spec.size_mode.value}")
    if spec.market_guard is not MarketGuard.NONE:
        parts.append(f"guard {spec.market_guard.value}")
    return " | ".join(parts)


def repeat_of(spec: StrategySpec, tried: Sequence[TriedSpec]) -> str | None:
    """Name of an earlier trial with exactly the same rules, if any (names are ignored)."""
    key = spec_hash(spec)
    for t in reversed(tried):
        if t.spec is not None and spec_hash(t.spec) == key:
            return t.name
    return None


def build_propose_prompt(idea: str, tried: Sequence[TriedSpec]) -> str:
    """The task, the catalogue and the limits; earlier specs' rules to avoid repeats."""
    lines = [
        "You design monthly long-only stock-ranking rules for NSE (a research lab).",
        "Turn the user's idea into ONE spec. Use only the blocks, filters and groups below.",
        "A score = weighted sum of z-scored blocks; the top stocks are held, rebalanced monthly.",
        "",
        f"User idea: {idea.strip()}",
        "",
        "Blocks (weight from -1 to 1; negative = lower is better):",
        *(f"- {b.value}: {text}" for b, text in BLOCK_HELP.items()),
        "Filters (optional):",
        *(f"- {f.value}: {text}" for f, text in FILTER_HELP.items()),
        "Market guard (optional, 'market_guard'):",
        *(f"- {m.value}: {text}" for m, text in GUARD_HELP.items()),
        "Group by (optional):",
        *(f"- {g.value}: {text}" for g, text in GROUP_HELP.items()),
        "",
        "Limits:",
        f"- 1 to {MAX_BLOCKS} blocks (per group when grouped; then leave 'blocks' empty)",
        f"- top_n {MIN_TOP_N} to {MAX_TOP_N}; buffer_rank from top_n to {MAX_BUFFER_RANK}",
        f"- stop_pct {MIN_STOP_PCT} to {MAX_STOP_PCT} or null (no stop);"
        f" hold_months 1 to {MAX_HOLD_MONTHS}",
        f"- size_mode: {' or '.join(m.value for m in SizeMode)}",
        "- Give a short 'name' and restate the idea in 'idea'. Answer with JSON only.",
    ]
    recent = list(tried)[-MAX_TRIED:]
    if recent:
        lines += [
            "",
            "Already tried (rules only; do not propose the same rules again):",
            *(f"- {t.name}: {rules_line(t.spec) if t.spec else 'rules not saved'}" for t in recent),
        ]
    return "\n".join(lines)
