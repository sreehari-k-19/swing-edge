# ADR 0014: AI swing lane (ask any day, paper only)

Status: Accepted (user, 2026-12-15: "the AI should work like this ... any good swing trade now ... on a button when my server is active")

## Context

The AI full plan (ADR 0009 C) runs only on a new v2 card, so at most once a month. The user wants the AI to look for a good swing trade on any day, on demand, and paper-trade it. Swing, not intraday.

## Decision

A new paper lane `ai_swing`, separate from v2, the AI picks, the AI full plan and the veto lane.

- **Trigger:** a button on the dashboard ("Ask AI now"), only while the server is on. `POST /ai/swing/ask`, header `X-Swing-Edge: ai-swing`. Not in the daily job.
- **Input:** the latest loaded day's momentum top 40 (the same facts as the AI full plan; ASM/GSM stocks excluded).
- **AI may set** (same hard limits as ADR 0009 C, enforced by code): buy at the next open or skip, weight 5-30%, stop 10-25% below the actual fill, hold 1-3 months. Never a price target, a stop price, a quantity or an order. JSON validated by Pydantic; if no model answers, nothing happens.
- **Paper account:** a simulation from the saved plans on real data (like the other AI lanes), Rs 1,00,000 of notional capital, costs and gap-at-open fills as for the other lanes. A plan fills at the next open after its day.
- **Extra guards:** at most 5 open positions; a stock is not bought again while held; no re-buy of a stock for 30 days after a stop-out; a hold ends on the day it is over (calendar months from the fill), not only at the next plan.
- **Storage:** own table `ai_swing_plans`, one plan per data day (asking again the same day with the same facts reuses the saved answer).
- Label everywhere: "untested". No promise of returns. No real money until the lane earns its own gate; the user places every real order by hand.

## Consequences

- CLAUDE.md §5 gets one more scoped exception (this ADR).
- The lane shows as a sixth row in the lane table and is judged like the others: "too early" until about 3 months.
- No look-ahead: a plan made on day T uses data up to T's close; it fills at T+1 open or later.

## Amendment 2026-12-15: live move in the facts

When "Ask AI now" is pressed in market hours and the Upstox token is set, each stock's line also carries `live today +x% vs last close` (live price from the read-only LTP API against the last loaded close). It is a fact for the AI to read, not a rule: the AI sets nothing new, all limits are unchanged, and a dead price source just means the old prompt without that field. Outside market hours, or without a token, the prompt is unchanged. Not backtestable, so the lane stays untested.

## Amendment 2026-12-16

The hold is now 2 to 3 weeks and the lane carries a formula profit target (fill + 2 x the stop distance): see ADR 0016.
