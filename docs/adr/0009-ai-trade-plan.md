# ADR 0009: AI trade advice, tested exit and size rules, and an AI full trade plan

Date: 2026-12-13 · Status: Accepted (user approved 2026-12-13: options A, B and C, with
the limits below)

## Context
ADR 0008 lets the AI choose up to 5 stocks; entry (next open), size (equal weight) and
holding (to the next list) stay fixed formulas, and there is no stop loss. The user asked
why the AI does not also suggest timing, size, holding period and a stop. The reasons:
AI-set values cannot be backtested (the models know the past), an LLM's confidence is not
a measured edge, and mixing many rules would make the pick scorecard meaningless. The user
chose all three options below, knowing that C is untested and changes a core rule.

## Decision
**A. AI advice notes (advice only).** For each AI pick the model may add short notes on
timing (e.g. "results in 4 days, could wait"), size ("very volatile, consider smaller"),
a stop idea and holding. Notes are shown next to the fixed-formula values and never change
them. Every note is stored, so later we can check whether following it would have helped.

**B. Tested rule options in the lab (ADR 0007).** Strategy specs gain fixed-formula exit
and size options: a trailing stop (sell at the next open after a close more than X% below
the highest close since buying; a gap fills at the open), holding 1 to 3 months, and
size by inverse volatility instead of equal weight. They pass the lab gate like any spec.
A rule that passes can later become a formula through the normal approval path.

**C. AI full trade plan (untested, separate list).** A third list, "AI full plan", where
the AI also sets, per stock and only inside these limits (enforced by code; any value
outside is rejected):
- **Size:** 5% to 30% of the money put in; the total at most 100% (rest stays cash).
- **Stop loss:** 10% to 25% below the buy price, turned into a price by formula at the
  fill. Checked on daily closes; a breach sells at the next open (gaps fill at the open).
- **Hold:** 1 to 3 months; sells happen only at month-end fills (end-of-day data).
- **Entry:** "buy at the next open" or "skip". Limit-price entries wait for the live price
  API the user plans to add later (Phase 3); they need a new decision then.
The list has its own paper scorecard next to the ADR 0008 picks and momentum v2. It never
changes the v2 card, alerts or the v2 paper portfolio. Real money on it should wait for
at least 3 to 6 months of tracking.

## Rule change
CLAUDE.md §5 said "the AI never sets entry, stop, target or quantity". It now has one
scoped exception: inside the separate "AI full plan" list only, the AI may set size,
stop, hold and buy-or-skip within the limits above. The AI never sets price targets, and
never places orders; the human places every order by hand.

## Consequences
- New code: advice fields on picks (A); stop, hold and size options in the lab spec and
  backtester, with tests that the defaults reproduce v2 exactly (B); an `ai_plans` table,
  a plan simulator with stops and multi-month holds, a scorecard and a dashboard section
  (C).
- Expected outcome: C may well do worse than v2. The scorecard will show it.

## Amendment 2026-12-16

The hold limit of option C is now 2 to 3 weeks and the plan carries a formula profit target: see ADR 0016.
