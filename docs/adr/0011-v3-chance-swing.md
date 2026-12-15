# ADR 0011: v3 "trade on chance" swing, researched next to v2

Date: 2026-12-15 · Status: **Accepted** (user approved 2026-12-15)

## Context
v2 (monthly momentum, ADR 0005) is live on paper and buys only after a month-end. The user
wants trades when a chance shows up: buy a strong stock on a signal, sell at a goal or stop,
reuse the money for the next chance. The old swing setups failed Gate B because tight stops
(≤ 8%) made R small, so costs (~0.12R) ate the edge (≤ ~0.10R). Upstox minute bars exist
from 2022-01-03 (checked 2026-12-15, read-only token), so the buy time after 9:15 can be tested.

## Decision (proposed)
- v2 stays live and is the fallback. v3 is research until it passes Gate v3, then gets its
  own paper account; v2's paper account and cards are not touched.
- v3 = momentum top 40 (v2 ranking, one copy) + a daily trigger + fixed-formula stop, goal
  (2–3R) and time stop. Sizing by the spec risk engine. Same regime and ASM/GSM rules.
- Signals use T's close; fills at T+1 open or a tested later minute rule; gaps past the stop
  fill at the open. Minute bars only for the buy-time test (2022+), never for selection.
- The AI only fills lab specs (ADR 0007); no price targets from the AI for live trades.
- Gate v3 and build steps: `docs/phase-v3-chance-swing.md`.

## User decisions (2026-12-15)
- v3 gets its own paper account, Rs 1,00,000, separate from v2.
- Spec risk limits stay: 1% risk per trade, 5% total open risk, 20% cap per stock, 2 per sector.
- **Rule change (v3 only):** v3 may test stops from 8% to 15% below entry. The spec's 8% cap
  still applies to everything else. Loss per trade stays 1% (a wider stop buys fewer shares).

## Consequences
- New backtester mode (enter any day), new trigger and exit blocks, an Upstox minute loader
  with a raw cache, a v3 lab spec. No new dependency.
- More trials raise the risk of a lucky result; every v3 trial is logged and counted.

## Amendment 2026-12-15: v3 paper lane although Gate v3 failed
The user asked to run all plans in parallel. v3 runs as a **research paper lane** only: its own
account (separate from v2), suggestions only, no orders, no real money, a banner saying it
failed its gate. It is the same simulator replayed daily, so no rule is copied. A Start/Stop
switch blocks new buys only; exits always run and the off days are logged. Finding: at
Rs 1 lakh the risk rules leave v3 with no trades, so the paper capital is the user's choice.
