# ADR 0003: Sources for data with no free history, and what the backtest covers

Date: 2026-12-12 · Status: Accepted (decided by the user)

## Context
NSE's website JSON APIs (corporate actions, board meetings, FII/DII) need website-session cookie scraping, which this project does not do (ADR 0002). Free sources do not give point-in-time history for fundamentals, events or FII/DII flows back to 2015.

## Decisions

| Data | Live (daily) | Backtest |
|---|---|---|
| Splits and bonuses | NSE corporate actions (public JSON) > yfinance for unexplained gaps, plus a price-gap check | Same: adjusted history |
| Results / board meetings / ex-dates | NSE board meetings (public JSON, with announcement time) + ex-dates from NSE corporate actions | **Used** (revised 2026-12-12): an event blocks a setup only if announced by the setup day; ex-dates count as known 7 days before (SEBI notice rule) |
| Fundamentals (Gate 2, 20% of score) | Weekly dated yfinance snapshots (`data fundamentals`), incl. sector/industry; Screener import later | **Not used** until our own snapshot history is long enough. No look-ahead bias |
| FII/DII flows | Latest day only from the public `api/fiidiiTradeReact` endpoint (no session), collected daily from now on | **Not used** (no history; NSDL FPI history only if supplied by hand) |
| Bulk / block deals | Latest day only from public `nsearchives …/content/equities/bulk.csv` and `block.csv`, collected daily from now on | **Not used** (history API refuses plain requests: 503) |
| Delivery %, index, VIX | NSE archive files | Used (full history available) |

**Corporate actions method** (revised 2026-12-12, once the NSE endpoint proved usable without a session):
1. Load NSE corporate actions for 2015 → today (one request per year) and parse the subjects: "Bonus a:b" → (a+b)/b; "Face Value Split From Rs X To Rs Y" → X/Y; consolidations below 1. Bonus NCRPS and debentures are skipped (not equity).
2. Scan each stock for overnight drops of 20% or more (prev close / open ≥ 1.25).
3. Priority: manual CSV > NSE > yfinance. yfinance is asked only for a gap the first two do not explain, and only an action that explains such a gap is added (avoids double-adjusting when sources date a split a day apart).
4. Actions with an ex-date after the stock's last candle are ignored until they take effect.
5. Gaps nobody explains go to `data/review/corp_action_suspects.csv`; confirmed ones go into `data/manual/corp_actions.csv`.
6. Adjust OHLC for splits and bonuses only (spec), not dividends.

**Universe:** historical Nifty 200 membership is not free. The point-in-time universe is every EQ stock with average daily turnover above ₹20 crore and price above ₹50, computed from bhavcopy. Gate 2 applies this same turnover rule, so a Nifty 200 stock below ₹20 crore could never trade anyway: in practice the result is the same.

## Plan for data without history (from the user's notes, 2026-12-12)

**Fundamentals**
- Now: out of the backtest; paper trading compares trades the fundamentals filter passed against those it blocked.
- Start today: a weekly job saves a dated snapshot of each universe stock's fundamentals (Screener export or yfinance). After 1-2 years this is our own true point-in-time history.
- Later, the real fix: backfill from quarterly XBRL filings on NSE/BSE. Each filing is dated, so it gives exactly what was known on each day.
- Rough test only: Screener's ~10 years of quarterly results with the 60-day lag. Restated figures can differ, so results are flagged as approximate.
- Paid vendor history: an option if the work is ever not worth it.

**FII/DII**
- Start today: the daily collector (Step 4.1).
- FII backfill: NSDL FPI daily data, downloaded once. DII history: skip.
- **Decided 2026-12-12:** v1 regime uses only Nifty 50/200 DMA + India VIX (spec). FII/DII is market-wide, so once enough daily history is collected it may be added as an extra regime input (Gate 1) only, never to the stock score, after a walk-forward test.

**Rule for both:** anything without history is tested in paper trading, not the backtest.

## Consequences
- Backtest score weights in v1: the fundamentals 20% and the FII part of smart money are left out, and the other weights scale up in proportion. Live scoring adds FII/DII and bulk/block deals once the daily collector has run for a while; until then smart money (15%) = delivery % only.
- Paper trading must compare the expectancy of trades that the live-only filters (fundamentals, news) passed against those they blocked. The event filter is now backtested.
- Gate B numbers come from a price/volume/delivery system. This is stated in every backtest report.
