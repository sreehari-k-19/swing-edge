# ADR 0015: Live paper watch (while the server runs)

Status: Accepted (user, 2026-12-15: "when my server is on, check live prices with our strategy and paper trade it, so we know what worked")

## Context

All lanes fill at the next open, from end-of-day files. The user wants the running server to watch live prices and paper-trade the existing strategies at once, so the paper result shows how live timing works. Orders are never placed.

## Decision

- **A live watcher** runs inside the API process, only while the server is on and an Upstox Analytics Token is set (ADR 0010: read-only, GET only). It polls LTP prices every `SWING_LIVE_POLL_SECONDS` (default 10, minimum 5) in market hours (09:15-15:30 IST, weekdays). No token or the source down: it says so and does nothing.
- **Two live paper lanes**, each with its own Rs 1,00,000 ledger, tagged by lane:
  - `live_v2`: the waiting v2 card. Buys fill at the live price when the price is at most 5% over the card reference (`GAP_LIMIT`); sells of held stocks fill at the live price. Quantities come from the card.
  - `live_ai_swing`: the latest AI swing plan (ADR 0014), if it was made on the latest loaded day. Same limits: at most 5 open, 30-day re-buy cooldown, the stop price is a formula from the actual fill, the hold ends on its day. Intraday: a live price at or below the stop sells at that price.
- **No new strategy.** Only the fill time and price change. The official lanes (next-open fills) are untouched, so the two can be compared: does live timing beat next-open?
- **Costs** as for every lane (`side_costs`). Each fill is stored with its lane, reason (card, plan, stop, hold) and the reference day, one fill per (lane, reference day, symbol, side).
- **Holiday guard:** there is no holiday calendar, so if no watched price differs from its last close, the market is treated as closed and nothing fills.
- **No look-ahead:** a card or plan is made from data up to its day's close; the live fill happens after that, on a later day.
- Not backtestable (history is end-of-day). Labelled untested. Paper only; the user places every real order by hand.

## Consequences

- New table `live_paper_fills`, new `/live/status` and `/live/book`, a "Live" dashboard tab.
- Results mean little before about 3 months of live days.
