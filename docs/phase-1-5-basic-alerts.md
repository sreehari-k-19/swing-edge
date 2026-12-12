# SwingEdge – Phase 1.5: Basic Live Alerts

> **Placement** (see the roadmap at the top of `docs/BUILD_STEPS.md`): after the core system (BUILD_STEPS Phases 0–4: data, signals, risk, backtest with Gate B passed, daily pipeline with the Telegram bot and journal) and before the AI decision engine (`docs/phase-2-ai-decision-engine.md`). Risk formulas are unchanged.
>
> **Notes** (added by Claude, 2026-12-12):
> - The "Module structure" section was empty in the source note; still to be supplied. Proposed home, following `docs/ARCHITECTURE.md`: rules in `domain/alerts/`, the polling job in `entrypoints/jobs/`, the quote client (Upstox/Angel One) in `infrastructure/market_data/`, Telegram in `infrastructure/notifications/`.
> - "Market shock: pause new entries" is a new trading rule (not a risk formula). It only stops entry alerts for the day.

## Goal
Live alerts for swing trade entries and exits during market hours, using simple polling in Python. No order placement.

## Prerequisites
- Phase 1 complete: screener, risk engine and trade cards working
- Backtest of the trend pullback setup passed
- Free Upstox or Angel One account with API access (market data only)

## Scope
- Watchlist = today's trade cards + all open trades (max 20 symbols)
- Python job polls live quotes every 60 seconds, 9:15 AM to 3:30 PM IST, trading days only
- Alerts sent via Telegram bot

## Alerts
| Alert | Trigger |
| --- | --- |
| Entry zone | Price inside entry zone |
| Gap skip | Open above skip level → "skip today" |
| Near stop | Price within 1% of stop on an open trade |
| Stop hit | Price at or below stop |
| Target hit | Price at or above 2R target → book partial, start trailing |
| Time stop | Day 7 with less than 1R progress (sent at 3:00 PM) |
| Market shock | Nifty down more than 2% intraday → pause new entries |

## Rules
- Alerts never place orders; you act in the broker app (GTT/OCO stops stay active)
- Same alert for the same symbol suppressed for 15 minutes
- Each alert has "taken" / "skipped" buttons that log to the journal
- If the data API fails 3 times in a row, send one "live data down" alert and keep retrying
- API keys in .env; read-only market data permissions only

## Module structure
> _Empty in the source note; still to be supplied (see the proposal above)._

## Acceptance criteria
- All alert rules covered by unit tests with sample price data
- Runs a full trading day with no crash and no duplicate alerts
- "Taken / skipped" buttons write correct entries to the journal
- Alert arrives within 2 minutes of the trigger price being reached

## Upgraded in Phase 3
Go live-service with WebSocket ticks, breaking-news alerts, React push notifications, optional intraday module.
