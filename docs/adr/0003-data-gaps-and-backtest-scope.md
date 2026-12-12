# ADR 0003: Sources for data with no free history, and what the backtest covers

Date: 2026-12-12 · Status: Accepted (decided by the user)

## Context
NSE's website JSON APIs (corporate actions, board meetings, FII/DII) need website-session cookie scraping, which this project does not do (ADR 0002). Free sources do not give point-in-time history for fundamentals, events or FII/DII flows back to 2015.

## Decisions

| Data | Live (daily) | Backtest |
|---|---|---|
| Splits and bonuses | NSE corporate actions (public JSON) > yfinance for unexplained gaps, plus a price-gap check | Same: adjusted history |
| Results / board meetings | yfinance earnings dates plus a manual `events.csv` | **Not used.** Judged in paper trading, like news |
| Fundamentals (Gate 2, 20% of score) | Screener export, with yfinance fallback | **Not used.** No look-ahead bias |
| FII/DII flows, bulk/block deals | **Deferred**: cash-market FII/DII is only on the cookie-gated API; no archive file exists | **Not used** |
| Delivery %, index, VIX | NSE archive files | Used (full history available) |

**Corporate actions method** (revised 2026-12-12, once the NSE endpoint proved usable without a session):
1. Load NSE corporate actions for 2015 → today (one request per year) and parse the subjects: "Bonus a:b" → (a+b)/b; "Face Value Split From Rs X To Rs Y" → X/Y; consolidations below 1. Bonus NCRPS and debentures are skipped (not equity).
2. Scan each stock for overnight drops of 20% or more (prev close / open ≥ 1.25).
3. Priority: manual CSV > NSE > yfinance. yfinance is asked only for a gap the first two do not explain, and only an action that explains such a gap is added (avoids double-adjusting when sources date a split a day apart).
4. Actions with an ex-date after the stock's last candle are ignored until they take effect.
5. Gaps nobody explains go to `data/review/corp_action_suspects.csv`; confirmed ones go into `data/manual/corp_actions.csv`.
6. Adjust OHLC for splits and bonuses only (spec), not dividends.

**Universe:** historical Nifty 200 membership is not free. The point-in-time universe is every EQ stock with average daily turnover above ₹20 crore and price above ₹50, computed from bhavcopy. Gate 2 applies this same turnover rule, so a Nifty 200 stock below ₹20 crore could never trade anyway: in practice the result is the same.

## Consequences
- Backtest score weights in v1: the fundamentals 20% and the FII part of smart money are left out, and the other weights scale up in proportion. Live scoring also has no FII/DII or bulk-deal data until a permitted source is found, so smart money (15%) = delivery % only.
- Paper trading must compare the expectancy of trades that the live-only filters (events, fundamentals, news) passed against those they blocked.
- Gate B numbers come from a price/volume/delivery system. This is stated in every backtest report.
