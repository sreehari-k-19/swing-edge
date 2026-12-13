# SwingEdge – Phase 1.5: Basic Alerts (v2 momentum)

Status: **approved by the user 2026-12-13 and built the same day** (rewritten for strategy v2, ADR 0005). Build order below; all 6 steps done.

> **Why rewritten.** The first version was for swing trades: entry zones, stops and targets watched every 60 seconds. Strategy v2 is a monthly momentum portfolio with **no per-trade stops or targets** and one rebalance a month, so those alerts no longer apply. The original text is kept at the end for reference.

## Goal
Tell the user, at the right moment, what to do and what to watch, for a monthly momentum portfolio. Never place orders: the user acts in the broker app.

## Principles
- **End-of-day data first.** Momentum decides on closing prices, so almost every alert can use the data the evening job already loads. No live-price feed is needed in v1 (removes the daily broker-token login).
- **Every alert has a trigger and an action.** If an alert would not change what the user does, it is a digest line, not an alert.
- **Same rules as the strategy.** Alerts read the momentum rules (ranks, buffer, regime) from the domain code; they never add trading rules of their own.
- **Quiet by default.** At most one evening message and one morning message on a normal day; urgent alerts only when something important happens.

## Alerts

| # | Alert | Trigger (data) | When | Action for the user | Urgency |
|---|---|---|---|---|---|
| 1 | **Rebalance card** | Month-end close (exists) | Evening | Read the card | Normal |
| 2 | **Order reminder** | A pending card exists | 8:45 AM next trading day | Place the listed orders at/near the open | Normal |
| 3 | **Gap warning** | On the fill day, a buy's open is > 5% above the card's reference price | After the fill (evening) | Know that the fill cost more than planned; nothing to undo | Info |
| 4 | **Regime change** | Daily regime flips (e.g. bullish → bearish) | Evening | Next card buys nothing new while weak; no action now | Info |
| 5 | **Holding crash** | A holding closes > 10% down in a day, or is in the F&O ban / ASM / GSM list | Evening | Check the news; the rules still say hold until month-end | Important |
| 6 | **Buffer watch** | A holding's momentum rank falls past 25 (it is sold below 30) | Weekly (Friday) | Expect it to leave at month-end | Info |
| 7 | **Event ahead** | A holding has results, a board meeting or an ex-date in the next 5 trading days | Evening | Be aware of the jump risk | Info |
| 8 | **Drawdown watch** | Paper equity falls 10% / 15% below its peak | Evening | 10%: awareness. 15%: spec says pause and review (the user decides; the enforced brake was rejected in testing) | Important |
| 9 | **System problem** | The daily job is blocked or failed, or did not run by 19:30 | Evening | Run `swing-edge daily`, read `swing-edge jobs` | Urgent |

Alerts 1 and 9 already exist (daily summary, rebalance card). The rest are new.

## Message design
- **Evening digest** (after `daily`): one Telegram message with the job status plus any alerts 3–8 that fired, most important first.
- **Morning reminder** (8:45 AM, only on fill days): the orders to place.
- **Urgent alerts** (5, 8 at 15%, 9) are sent as their own message so they stand out.
- **No repeats:** the same alert for the same symbol is not sent again within 5 trading days unless it gets worse (e.g. drawdown 10% → 15%).
- Every message ends with "Paper trading only" while Gate C is running.

## Not in v1 (moved to Phase 3, real time)
- Intraday price polling and a live feed (Upstox/Angel One WebSocket).
- Intraday market-shock alerts (Nifty −2% during the day): momentum does not act intraday.
- "Taken / skipped" buttons in Telegram: v1 logs fills with `swing-edge journal add`; buttons need the bot to receive replies (a small server), which comes with Phase 3.

## Module structure
Follows `docs/ARCHITECTURE.md` (dependencies point inward):

| Layer | Where | What |
|---|---|---|
| Domain | `domain/alerts/` | `Alert` model (kind, symbol, urgency, text) and one pure rule function per alert (e.g. `holding_crash(candles, holdings)`), the repeat-suppression rule, digest ordering |
| Application | `application/use_cases/alerts.py` | `evening_alerts(...)` and `morning_reminder(...)`: gather data through ports, run the rules, save sent alerts |
| Ports | `application/ports/` | `AlertLog` (sent alerts, for repeat suppression); existing `Notifier` |
| Infrastructure | `infrastructure/persistence/` | `alerts_sent` table; existing Telegram notifier |
| Entrypoints | `entrypoints/jobs/` | evening: a new `alerts` step at the end of `daily`; morning: `swing-edge morning` + a second launchd job at 8:45 on weekdays |
| Dashboard | `frontend/src/features/today/` | "Alerts" panel listing today's alerts (read from a new `/alerts` endpoint) |

## Acceptance criteria
- Every alert rule has unit tests with sample data, including "does not fire" cases.
- No alert is sent twice within its suppression window; a worse level is sent again.
- A full simulated month (card → morning reminder → fill → evening alerts) runs end to end in an integration test with a fake notifier.
- An alert that fails to send is logged and retried at the next run, never lost silently.
- The morning reminder arrives by 8:50 AM on a fill day when the Mac is awake.

## Build order (after approval)
1. Domain: `Alert` model, rules 3–8, suppression, digest (tests first).
2. Storage: `alerts_sent` table + `AlertLog`.
3. Evening: `alerts` step in `daily`, digest + urgent messages.
4. Morning: `swing-edge morning` + launchd job.
5. API `/alerts` + dashboard panel.
6. End-to-end simulated month test; docs.

---

## Original v1 text (swing trades, superseded)

Goal: live alerts for swing trade entries and exits during market hours, using simple polling in Python; watchlist = today's trade cards + open trades (max 20); poll every 60 s 9:15–15:30; alerts: entry zone, gap skip (open above skip level), near stop (within 1%), stop hit, target hit (2R, book partial), time stop (day 7 with < 1R, 3 PM), market shock (Nifty −2% intraday); same alert suppressed for 15 minutes; "taken/skipped" buttons logging to the journal; "live data down" after 3 failures; read-only API keys. Acceptance: rules unit-tested, a full day without crash or duplicates, buttons write the journal, alert within 2 minutes of the trigger. Upgraded in Phase 3: Go live-service with WebSocket ticks, breaking-news alerts, React push notifications, optional intraday module.
