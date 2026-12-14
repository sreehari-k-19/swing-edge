# ADR 0010: Upstox read-only checks (9:20 entry check, backup close)

Date: 2026-12-14 · Status: Accepted (user approved 2026-12-14: build the Upstox checks,
Analytics Token, warn at a 5% gap up)

## Context
The spec lists Upstox as the live-price source for the 9:20 AM entry check and asks for a
second close source compared on a sample (gap > 0.5% raises an alert). Until now no code
used Upstox; the backup close came from yfinance. A normal Upstox access token expires
every day and needs a login. Upstox's **Analytics Token** lasts 1 year, allows GET APIs
only (it cannot place, change or cancel orders) and needs no static IP for market data.
Account data (holdings, orders) needs a static IP, so it is out of scope.

## Decision
- Token: `SWING_UPSTOX_ANALYTICS_TOKEN` (Analytics Token). Empty = the checks fall back
  with a logged warning: the backup close uses yfinance, the entry check is skipped.
- **Entry check** (`swing-edge entry-check`, launchd weekdays 09:20): when a rebalance card
  waits to be filled, fetch live prices (LTP V3, one call per 500 stocks) for its buys and
  run the existing `gap_warnings` rule (5% above the card price, `GAP_LIMIT`). One copy of
  the rule: the evening check on NSE opens uses the same function. **Warns only**; the
  card is never changed. Source down → the message says to check prices in the broker app.
- **Backup close**: `UpstoxCloseSource` implements `BackupCloseSource` (daily candle from
  the historical V3 API, else today's bar from the intraday V3 API). Same 30-stock sample
  and 0.5% rule as before. A backup that returns no closes now raises a warning instead of
  passing silently.
- Instruments are `NSE_EQ|<ISIN>` from our symbols table. NSE files stay the primary data;
  Upstox history has no delisted stocks, so it is never used for backtests.
- Client: the existing `ArchiveClient` (rate limit 4/s, under Upstox's 50/s; retry with
  backoff on 429/5xx) with a Bearer header. No new dependency.

## Consequences
- Parsers were written from the V3 docs' examples. The first real call must be checked
  (the docs do not show an NSE_EQ response key) and a recorded fixture added.
- Upstox closes are raw; validation compares adjusted closes. They match on the latest day
  (the normal case); `validate --day` on an old day before a later split may mismatch.
- Skipping a gapped buy would be a trading-rule change: it needs a backtest and approval.
