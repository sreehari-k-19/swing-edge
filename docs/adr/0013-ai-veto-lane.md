# ADR 0013: AI veto lane (paper only, can only say "skip")

Date: 2026-12-15 · Status: **Proposed** (user said "complete full step" on 2026-12-15; the
adapter, table and CLI wait for an explicit "approved" because this adds a new AI role)

## Context
Several paper lanes run side by side (docs/phase-compare-and-steal.md). An LLM cannot be
backtested honestly (it already knows the past), so it only counts forward. The cheapest,
safest use of an LLM next to the v2 rules is as a **veto**: it may remove a stock the rules
chose, never add one and never change anything else.

## Decision
1. At each v2 card the LLM sees the card's buys and keeps (public facts only, the same fact
   lines as ADR 0008) and may mark up to **5** of them "skip", each with a one-line reason.
2. It cannot add a stock, set a price, size, stop, target or timing. A symbol not on the
   card, a repeated symbol or more than 5 vetoes makes the answer invalid (rejected).
3. The answer is Pydantic-validated JSON, stored with its prompt hash **before** the next
   open, and never edited afterwards.
4. Paper lane "v2 minus vetoes": the same equal-weight, next-open simulator and costs are
   run for plain v2 holdings and for the holdings left after the vetoes. The scorecard
   also shows how the vetoed stocks did against the kept ones.
5. Real money on the veto lane waits for at least 3 to 6 months of tracking and the
   user's approval. The human still places every order by hand.
6. If the LLM is down the lane reads "AI not run"; nothing else is affected.

## Rule change
CLAUDE.md §5: one more scoped exception, "in the separate veto lane the AI may mark card
stocks as skip (remove only)". Never prices, targets, sizes, or orders.

## Consequences
- New: `domain/ai/veto.py` (rules, prompt, scoring; done), then after approval an
  `ai_vetoes` table, an LLM adapter, `swing-edge ai veto --make/--score` and a fourth row
  in the lane compare table.
- Expected: little or no gain. The scorecard will show it.
