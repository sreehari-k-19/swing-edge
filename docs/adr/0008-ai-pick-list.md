# ADR 0008: AI pick list (untested, tracked on paper)

Date: 2026-12-13 · Status: Accepted (user approved 2026-12-13)

## Context
The user wants the AI to pick stocks and will check every pick by hand before placing any
order. Our rules (CLAUDE.md §5) say the AI never sets entry, stop, target or quantity, and
no strategy is relied on without a walk-forward test. An LLM's stock picks cannot be
backtested honestly: the models were trained on data up to about 2025 and may already
"know" what happened (look-ahead). The only honest test is forward tracking.

## Decision
1. **The AI chooses which stocks, nothing else.** Each month-end it picks 5 stocks from a
   pool: the momentum top 40 of that day's universe (liquid, data-checked). A symbol not in
   the pool is rejected. Quantity, entry (next open) and holding period (to the next pick
   list, like v2) are fixed formulas, never AI output.
2. **Facts in, JSON out.** The prompt holds public facts per stock: 3 months of price
   figures (1- and 3-month return, 6-1 momentum and rank, distance from the 52-week high,
   60-day volatility, worst 3-month drop, trading-value trend), 90 days of NSE filings
   with FinBERT mood, known events in the next 30 days, and the market regime. Never
   capital, quantities or account data. The answer is Pydantic-validated JSON: picks with
   reasons for, reasons against, risks, conviction and a summary.
3. **Separate and labelled.** The pick list is its own card, marked "untested AI picks".
   It never changes the momentum v2 card, alerts or the v2 paper portfolio.
4. **Tracked on paper.** Each list is stored with its prompt hash. A scorecard counts the
   picks as bought equal-weight at the next open and sold at the next list's fill, with
   v2's cost model, and compares the chain with momentum v2 and Nifty 200.
5. **Human in the loop.** The user checks each pick and places any order by hand. Real
   money on AI picks should wait until the scorecard has held up for at least 3 months.
6. **Runs without the LLM.** If no analyst answers, the list is "AI not run"; nothing else
   is affected. Gemini first, then Ollama (ADR 0006).

## Consequences
- New: `domain/ai/picks.py`, an `ai_pick_lists` table, an `ai_picks` step on month-end
  days, `swing-edge ai picks`, `/ai/picks` endpoints and an "AI picks" dashboard page.
- The rule "the AI never sets entry, stop, target or quantity" still holds. The new part
  is that the AI may choose stocks for this separate, untested list.
- Most likely outcome: picks close to momentum v2, possibly worse after hype. The scorecard
  will show it.

## Amendment 2026-12-16 (ADR 0016)

Picks are no longer held to the next list. Code sells each pick on a fixed rule: stop 15% below the buy, target +30% (2 x the stop distance), or after 3 weeks, at the next open. The AI still picks only the stocks and sets none of these numbers.
