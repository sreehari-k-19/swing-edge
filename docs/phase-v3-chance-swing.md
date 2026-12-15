# Plan v3: "trade on chance" swing (research, next to v2)

Date: 2026-12-15 · Status: **Accepted** 2026-12-15 (ADR 0011)

## Why

The user wants trades when a chance shows up, not only at month-end: buy when a strong
stock signals, sell at a goal or a stop, then use the money for the next chance. Trades
come fast or slow, as the market gives them.

**v2 (monthly momentum) stays live and is the fallback.** v3 is built and tested next to
it. If v3 fails its gate, nothing changes.

## What failed before, and what is different now

The spec's three swing setups failed Gate B (ADR 0005): with 5–15 day holds and stops
capped at 8%, the edge per trade (≤ ~0.10R) was smaller than the cost (~0.12R).

v3 changes the things that caused that:

| Old swing setups | v3 |
|---|---|
| Any stock in the universe | Only the momentum top 40 (stocks already proven strong) |
| Tight stop (≤ 8%), so a small R and costs eat it | Wider stop (fixed formula, tested 8–15%) and a goal of 2–3R, so cost per R is smaller |
| No time limit tested with goals | Time stop: sell after N days if neither goal nor stop hit |
| Buy at the 9:15 open | Buy time after 9:15 tested on minute prices (see below) |

It may still fail. The test decides.

## How it works (each trading day)

1. **18:30:** after the daily data job, scan the momentum top 40 (v2's 6-1 ranking, same
   function) for a short-term trigger on today's close.
2. **Trigger** (fixed formulas, picked in the lab): e.g. close at a new 20-day high with
   volume above 1.5× its 20-day average; or a pullback to the 20-day average that turns up.
   Lookbacks in days, weeks and months are all allowed as tested blocks.
3. **Card:** buy price (next morning), stop, goal and time stop, all by formula. Size by the
   spec risk engine (1% risk per trade, 20% cap per stock, 5% total open risk, 2 per sector).
4. **Next morning:** buy, at the tested buy-time rule (9:15 open, or a later rule that passed).
5. **Each evening:** goal hit → sell; stop hit → sell (a gap past the stop fills at the open);
   time stop → sell. Money freed → room for the next card.
6. Weak market (v2 regime: Nifty < 200 DMA or VIX > 24) → no new buys. ASM/GSM stocks → no buys.

Example: Mon, stock X closes at a 20-day high on big volume → card. Tue, buy at 100, stop 90,
goal 120 (2R), time stop 20 days. Fri, it hits 120 → sell. Next signal → next trade.

## Minute prices (buy time after 9:15)

Checked 2026-12-15 with our Upstox Analytics token (read-only): the V3 historical candle
API gives **1-minute bars from 2022-01-03** (375 bars a day); Dec 2021 and older return
nothing.

- **Signals and exits:** 10 years of NSE daily data (2016–2026), point-in-time universe.
- **Buy time:** tested on 2022–2026 minute bars, only for the stocks and days the daily test
  actually bought. Rules to compare: 9:15 open, 9:30 price, first 15-minute low break-up,
  VWAP by 10:00. The rule must beat the plain 9:15 open after slippage, or we keep 9:15.
- Upstox has no delisted stocks: trades with no minute data use the open and are counted.
- Minute bars are cached in `data/raw/upstox/`, one file per stock per day, fetched once,
  rate-limited (ADR 0010 client).
- **Live:** a 9:15–10:00 watcher uses Upstox live prices for a waiting card and alerts when
  the tested buy rule fires. Alerts only; the user places every order.

## More buy-time tests (user, 2026-12-15)

On the same 2022+ minute bars, S5 also tests:
- **Late buy:** yesterday's signal bought at any time of day (the user opens the dashboard at,
  say, 1 pm). Measures how much worse than 9:15 it is.
- **Live signal:** the trigger crossing during the day (e.g. above the 20-day high at 11 am)
  vs waiting for the close. If it passes, the dashboard can act live when opened.

## Start/Stop switch (user, 2026-12-15, step S8)

A dashboard switch turns v3 **new buys** on or off. Open trades keep their stop, goal and time
exits even when off (a stop must always be watched). On/off days are logged, so paper results
are compared with the backtest on the same days only.

## The AI's job

The AI works in the lab only (ADR 0007): it fills a typed spec choosing which tested
trigger blocks, lookbacks, stop width, goal R and time stop to try. It never writes code,
never sees test results (rules only, ADR 0007 amendment) and never sets a price target
for a live trade. Every trial is logged and counted.

## Gate v3 (must pass before paper trading)

Walk-forward, out-of-sample, after costs, same years as v2:

- CAGR above **v2** out-of-sample (17.2%), or the same CAGR with a clearly lower drawdown.
- Sharpe > 0.8 and above v2; Monte Carlo 95th-percentile drawdown below the benchmark's.
- Edge per trade after costs > 0 in at least 6 of 9 test years.
- Stable at ±20% on trigger lookback, stop width, goal R and time stop.
- Number of trials reported with the result (more trials → more doubt).

Pass → its own paper account next to v2 (v2 paper is not touched). Real money only after
Gate C on its own paper record.

## Build steps (after the OK)

1. **S1** Domain: trigger blocks (days/weeks/months), exit rules (stop, goal R, time stop). Tests first.
2. **S2** Backtester mode "enter any day, exit on rule", reusing the event-driven engine (ADR 0004).
3. **S3** Lab spec gains v3 fields; `lab run` works for v3 specs; baseline v3 trial logged.
4. **S4** Upstox minute-bar loader + cache (infrastructure), with a recorded fixture.
5. **S5** Buy-time test on 2022–2026 minute bars.
6. **S6** Gate v3 report → user decides.
7. **S7** (only if passed) Daily v3 card, paper account, 9:15–10:00 live watcher, dashboard tab.
8. **S8** "Run check now" dashboard button + the check runs at login, for days the Mac was off
   (user, 2026-12-15). It runs the same evening check: the v3 paper account trades by itself,
   real trades show only as suggestions the user places by hand. A card made after the 9:15 open
   is marked "late, price moved" (late buys are less tested; S5 measures the cost). Stale
   signals are dropped. Local only (127.0.0.1); the first API write action gets its own ADR.

## User decisions (2026-12-15)

Answers: 1 = separate Rs 1,00,000; 2 = keep the limits; 3 = yes, test 8–15% (v3 only).

The questions were:

1. Paper money for v3: a separate Rs 1,00,000, or split the existing one? (Proposal: separate.)
2. Keep the spec risk limits as they are (1% per trade, 5% total open risk)? With a 10% stop
   that means about 5 open trades at most. (Proposal: keep; risk rules never loosen.)
3. The spec caps a stop at 8% below entry. v3 wants to test 8–15%. The money lost per trade
   stays 1% (a wider stop means fewer shares), but it is still a change to a spec number and
   needs your explicit OK. If no: v3 tests only stops up to 8%.
