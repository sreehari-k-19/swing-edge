# ADR 0004: One event-driven backtester, no vectorbt

Date: 2026-12-12 · Status: Accepted

## Context
BUILD_STEPS planned a fast vectorbt backtest (Step 3.1) plus a separate event-driven one (Step 3.2). Two engines means two copies of the entry, exit, sizing and cap rules, which can drift apart. CLAUDE.md requires one copy of every rule.

## Decision
A single day-by-day backtester in `application/backtest/` that calls the same domain code as the live run: `trend_pullback_days`, `quality_reasons`, `event_reasons`, `score_signal`, `plan_trade`, `exit_fill`, `round_trip_costs`. Indicators and setup triggers are computed once per symbol, vectorised (they are causal), so the loop only does portfolio work. vectorbt is not added.

**Day order** (signal on T, act on T+1):
1. Fill pending orders at T's open: skip if the open is above `skip_above` or at/below the stop; otherwise fill at the open.
2. Exits on T's bar for every open trade (`exit_fill`: gap past stop fills at the open; stop before target on the same bar). Then the time stop at T's close (7 days without 1R). Safety exit at T's close after `MAX_HOLD_DAYS`.
3. Mark equity at the close.
4. Signals at T's close → Gates 1–5 → risk engine → orders for T+1.

## Consequences
- Backtest and live trading cannot disagree on a rule.
- v1 exits the whole position at the 2R target. The spec's "book 2R, trail the rest" is a later variant, tested on its own.
- Steps 3.1 and 3.2 merge into one step.
