# AI Swing Trading Helper: Professional Build Plan

Dec 12, 2026 · @hari

## Goal and success targets

The helper is a personal decision-support system for NSE swing trades (2 to 15 day holds). It produces a short daily list of ranked setups with entry, stop loss, target, quantity and a written reason. You place every order manually in your broker app.

It is built to trade like a professional in process: tested rules, fixed risk, and a written record of every decision. It does not predict prices and does not promise a win rate.

| Metric | Target | Why it matters |
| --- | --- | --- |
| Win rate | 45 to 60% | Realistic for professional swing systems; 90% is not achievable without hidden large losses |
| Average reward to risk | 2:1 or better | Lets the system profit with fewer than half the trades winning |
| Expectancy per trade | Above +0.3R after costs | The single number that says the edge is real (R = amount risked per trade) |
| Risk per trade | 1% of capital | Ten losses in a row costs about 10%, which is survivable |
| Maximum drawdown | Under 15% | Beyond this, most traders abandon the system |
| Sample before judging | 50+ trades | Fewer trades mostly measure luck |

Out of scope for version 1: intraday trading, options, automatic order placement, and sharing signals with anyone else (which would need SEBI registration).

## Architecture and tech stack

Start as one Python application with SQLite, and grow into a Python + Go setup only when a part needs it. Python handles everything that analyses (data, signals, AI, backtesting); React is the frontend from day one, served by a FastAPI backend; Go is added later as an API gateway and for real-time trading. This keeps version 1 small enough for one person to finish and debug.

| Layer | Version 1 (start) | Version 2+ (add when needed) | Trigger to upgrade |
| --- | --- | --- | --- |
| Data ingestion | Python: jugaad-data, yfinance, feedparser, httpx | Same | — |
| Storage | SQLite (one file, easy backup) | PostgreSQL + TimescaleDB | Several services writing at once, or slow queries |
| Signals and risk engine | Python: pandas, pandas-ta | Polars for speed | Universe grows past 500 stocks |
| Backtesting | Python: vectorbt for fast research | Custom event-driven backtester | Before go-live, to model fills and gaps exactly |
| AI layer | FinBERT + local LLM (Ollama) or Gemini free tier | LightGBM ranker | Rules alone pass paper trading |
| Backend API | Python: FastAPI (REST, auto-generated OpenAPI docs) | Go gateway (Gin) in front of FastAPI | Several services, real-time feed, or heavy API traffic |
| Frontend | React + Vite + TypeScript; TradingView Lightweight Charts for candles with entry, stop and target lines; TanStack Query and TanStack Table; shadcn/ui + Tailwind; Recharts for equity curve and drawdown | Same React app, pointed at the Go gateway; WebSocket updates for live prices | Real-time service added |
| Scheduler | APScheduler or OS scheduler (cron / Task Scheduler) | Prefect | More than 5 jobs or complex retries |
| Alerts | Telegram bot | Same | — |
| Real-time and execution | None | Go live-service + Redis Streams or NATS | Swing system proven and you want intraday |
| Deployment | Your laptop: Python virtual environment + Vite dev server | Docker Compose on a small VPS | You need it to run while the laptop is off |

**How it grows**

1. **Version 1, one Python app:** modules `data`, `signals`, `risk`, `ai`, `journal`, `backtest`, plus a FastAPI backend, a React dashboard and Telegram alerts.
2. **Version 2, two services:** analysis-service (Python) exposes results over gRPC or REST; gateway-service (Go) sits between React and Python and serves the journal API and alerts; the React app only changes its API address.
3. **Version 3, real time:** live-service (Go) for broker WebSocket feed, live price checks and optional order execution, connected through Redis Streams or NATS.

Each module talks to others only through typed functions and plain data objects (for example a `Signal` and a `TradeCard` dataclass), never through shared global state. That rule is what makes splitting a module into its own service later a small job instead of a rewrite.

## Data layer

All signals use end-of-day data from official NSE files first, with free libraries as backup. Every dataset is validated before any signal runs.

| Data | Primary source | Backup | Refresh |
| --- | --- | --- | --- |
| Daily prices (OHLCV) | NSE bhavcopy via jugaad-data | yfinance (.NS symbols) | Daily, 4:30 PM IST |
| Corporate actions (splits, bonus, dividends) | NSE corporate actions file | yfinance actions | Daily |
| Delivery %, bulk and block deals | NSE reports | None | Daily |
| FII / DII flows | NSE daily FII/DII data | Moneycontrol page | Daily |
| India VIX, Nifty and sector indices | NSE index data | yfinance (^NSEI, ^INDIAVIX) | Daily |
| Fundamentals (quarterly results, ratios) | Screener.in export (manual, weekly) | yfinance financials | Weekly |
| Results and events calendar | NSE/BSE board meeting announcements | Company websites | Daily |
| News | Google News RSS, ET Markets, Moneycontrol, Business Standard RSS | NSE/BSE announcements | Twice daily |
| Live price (entry check only) | Upstox or Angel One free API (read-only) | Broker app, manually | On demand, morning |

**Validation rules (run before signals)**

- Every stock in the universe has today's candle; missing ones are flagged, not guessed.
- Price moves over 20% in a day are checked against corporate actions before use.
- Prices are adjusted for splits and bonuses so indicators stay correct.
- Primary and backup closes are compared on a sample; a gap over 0.5% raises an alert.
- A data freshness stamp is shown on the dashboard; signals are blocked if data is stale.

**Universe:** Nifty 200 plus any stock with average daily turnover above ₹20 crore.

**Survivorship bias:** build price history from the daily NSE bhavcopy archive rather than from today's stock list. Each day's file lists every stock that traded that day, so delisted and merged companies stay in the history automatically.

**Data check before any strategy work:** confirm you can load at least 5 years of clean, split-adjusted daily data for the full universe, with under 1% missing days. If this fails, fix the data first; every later result depends on it.

**Fundamentals fallback:** the weekly Screener.in export is the only manual step. If it is missed, the system uses the last export and shows its age on the dashboard; after 3 weeks it falls back to yfinance financials and flags fundamentals scores as lower confidence. Fundamentals change quarterly, so a week's delay does not affect signals.

## Strategy and signal engine

Signals pass through five gates in order; a stock must clear every gate to reach the trade list. Version 1 runs one setup; more are added one at a time, and each is backtested and tracked separately.

**Gate 1: Market regime**

| Regime | Condition | Action |
| --- | --- | --- |
| Bullish | Nifty above 50 DMA and 50 DMA above 200 DMA, India VIX under 18 | Full position sizes, all active setups |
| Neutral | Nifty between 50 and 200 DMA, or VIX 18 to 24 | Half size, pullback setup only, maximum 3 open trades |
| Bearish | Nifty below 200 DMA or VIX above 24 | No new long trades; manage open trades to their stops; park idle cash in a liquid fund or liquid ETF |

Staying in cash during a bearish regime is a deliberate position, not a gap in the system. Most swing-trading losses come from forcing long trades in falling markets.

**Gate 2: Liquidity and quality**

- Average daily turnover above ₹20 crore, price above ₹50
- Not in F&O ban list, not in ASM/GSM surveillance
- Fundamentals: sales and profit growth positive over 4 quarters, debt to equity under 1, ROE above 12%, promoter pledge under 10%

**Gate 3: Technical setup**

Version 1 runs the trend pullback setup only. Breakout and relative strength are added one at a time, each only after it passes the backtest criteria on its own, so you always know which setup earns or loses money.

| Setup | Entry rule | Typical hold |
| --- | --- | --- |
| Trend pullback | Price above 50 and 200 DMA, pulls back to 20 DMA, RSI(14) 40 to 50, closes back above prior day high | 5 to 10 days |
| Breakout | Close at a 20-day high, volume above 1.5x 20-day average, range under 1.5x ATR | 5 to 15 days |
| Relative strength leader | Top 10% by 3-month return vs Nifty, sector index above its 50 DMA, tight 5-day range | 10 to 15 days |

**Gate 4: Event and news filter**

- No results, board meeting or ex-date within the planned holding window
- AI news risk flag is not raised (see AI layer)
- Sentiment score over the last 5 days not strongly negative

**Gate 5: Score and rank**

Each surviving setup gets a 0 to 100 score from rules alone in version 1: technical quality 45%, relative strength 20%, fundamentals 20%, sentiment and smart money (delivery %, FII flows, bulk deals) 15%. When the ML ranker is added and passes its own test, it takes 25% and the others scale down in proportion. The top 3 to 5 by score go to the risk engine. Weights change only after a quarterly review, never automatically.

## AI layer

AI ranks, filters and explains; it never sets prices or makes the final decision. Each model has one job, and every AI output is logged so its value can be measured.

| Component | Model | Job | Cost |
| --- | --- | --- | --- |
| ML signal ranker | LightGBM (gradient boosting) | Estimates probability that a setup reaches target before stop, using 15 to 25 features (trend, volatility, volume, regime, sector strength, delivery %) | Free, local |
| Headline sentiment | FinBERT (ProsusAI/finbert) | Scores each headline positive, negative or neutral; averaged per stock over 5 days with time decay | Free, local CPU |
| News risk agent | Local LLM via Ollama (Qwen or Llama, 7 to 8B) or Gemini free tier | Reads news and filings for the 5 to 10 shortlisted stocks; flags fraud, pledge, downgrade, legal, management exits; writes a 3-line summary | Free |
| Trade explainer | Same LLM | Writes a plain-language reason for each pick from the computed numbers only | Free |
| Journal reviewer | Same LLM, weekly | Summarises patterns in your trade log (which setups, regimes and mistakes cost or made money) | Free |

**ML ranker rules**

- Added last, only after the rule-based system is profitable in paper trading. If the rules have no edge, ML cannot create one.
- Trained on every historical setup across the whole universe since 2015 (thousands of examples), not just your own trades.
- Labels come from the backtest: did the setup hit the 2R target before the stop within the holding window.
- Kept simple to avoid overfitting: 15 to 25 features, shallow trees, strong regularisation.
- Used first as a filter that removes the weakest 30% of setups, not as a precise probability.
- Trained only on data before the test period (time-series split, no shuffling); retrained quarterly.
- Kept only if it improves out-of-sample expectancy by at least 0.1R over rules alone; otherwise switched off.
- Feature importance reviewed every quarter so the model stays explainable.

**LLM guardrails**

- Gets only the stock's own news and numbers; never asked to predict price.
- Output is structured JSON (risk flag, reason, confidence) validated by code.
- Cached per article so the same news is never scored twice.
- If the LLM is unavailable, the system still runs with FinBERT only.

Upgrade path: if a paid API becomes worth it, swap in a Claude or Gemini paid model for the news agent only, still limited to shortlisted stocks to keep cost near zero.

## Risk engine and trade output

Risk rules are fixed formulas, unit-tested, and override every signal. A high-scoring trade that breaks a risk rule is dropped.

| Rule | Value |
| --- | --- |
| Risk per trade | 1% of capital (0.5% in neutral regime) |
| Stop loss | The tighter of: below recent swing low, or entry minus 1.5x ATR(14); never wider than 8% |
| Target | At least 2R; first target 2R, trail the rest with a 10 DMA or 2x ATR trailing stop |
| Time stop | Exit if price has not moved 1R in the expected direction within 7 trading days |
| Position size | Quantity = risk amount / (entry − stop), rounded down, capped at 20% of capital per stock |
| Cost filter | Skip the trade if round-trip costs exceed 0.3% of position value, or 15% of the planned risk |
| Broker choice | Use a broker with zero brokerage on delivery trades; statutory charges (STT, exchange, GST, stamp duty) still apply |
| Total open risk | Maximum 5% of capital across all open trades |
| Open positions | Maximum 5 |
| Sector cap | Maximum 2 open trades per sector |
| Weekly loss limit | Stop new trades for the week after a 3% weekly loss |
| Drawdown brake | At 10% drawdown, halve position size; at 15%, pause and review |
| Costs modelled | Brokerage, STT, exchange charges, GST, stamp duty, 0.1% slippage each side |

**Daily trade card (one per pick)**

| Field | Example |
| --- | --- |
| Stock and setup | ABC Ltd · Trend pullback |
| Score | 78 / 100 (rules score; ML probability shown once the ranker is active) |
| Entry zone | ₹502 to ₹506; skip if it opens above ₹510 |
| Stop loss | ₹482 |
| Target | ₹542 (2R), then trail |
| Quantity | 50 shares (risk ₹1,000) |
| Expected hold | 5 to 10 trading days |
| Reason | Plain-language summary from the trade explainer |
| Risks | News flags, upcoming events, sector exposure |

The example figures illustrate the format only.

## Backtesting and validation

No rule goes live until it passes every check below on data it was not tuned on. This step separates a professional system from a lucky one.

1. **Historical backtest:** 2015 to today on adjusted prices, including delisted stocks, with all costs and slippage.
2. **Walk-forward test:** tune on 3 years, test on the next 1 year, roll forward; only the combined out-of-sample results count.
3. **Regime split:** report results separately for bull, sideways and bear periods (for example 2020 crash, 2022 sideways).
4. **Monte Carlo:** reshuffle trade order 1,000 times to estimate worst likely drawdown and losing streak.
5. **Parameter stability:** results must hold when key settings move by ±20% (for example RSI 38 to 52); a sharp peak means overfitting.
6. **Paper trading:** 2 to 3 months of live signals with no money; compare fills and results to the backtest.

**Pass criteria for each setup**

| Check | Must be |
| --- | --- |
| Out-of-sample expectancy after costs | Above +0.3R |
| Profit factor | Above 1.4 |
| Number of trades | Above 200 in backtest |
| Maximum drawdown (Monte Carlo 95th percentile) | Under 20% |
| Profitable in at least | 2 of 3 regimes |
| Paper trading vs backtest | Expectancy within 30% |

**Bias checks built into the code**

- Signals use only data available at that day's close; entries fill at the next day's open or entry zone, and gaps past the stop are filled at the open price.
- Fundamentals are point-in-time: each quarter's results count as known only 60 days after the quarter ends (the latest date companies normally publish), because free sources show today's figures, not what was known then.
- Corporate actions are applied by their effective date.

**What cannot be backtested:** there is no free archive of past news, so the sentiment filter and news risk agent are validated only in paper trading. Backtests run without them, and paper trading measures whether they improve results (compare expectancy of trades they passed vs. trades they blocked).

## Journal, feedback loop and dashboard

The journal turns every trade into evidence. The system learns from it in a controlled, quarterly cycle, never trade by trade.

**Logged per trade (mostly automatic)**

- Signal snapshot: setup, score, every feature value, ML probability, sentiment, regime
- Plan: entry, stop, target, quantity
- Actual: fill price, exit price, exit date, exit reason (target, stop, time stop, manual)
- Result in rupees and in R, costs paid, estimated tax
- Your notes: did you follow the plan, emotion, mistakes (one tap tags: chased entry, moved stop, exited early)
- Skipped signals and what they would have returned

Broker contract notes or tradebook CSV can be imported to fill actual prices automatically.

**Feedback cycle**

1. **Weekly:** review open trades, rule breaks and the AI journal summary.
2. **Monthly:** stats by setup, regime, sector and score band.
3. **Quarterly:** retrain the ML ranker once it is active; propose weight or rule changes; walk-forward test each change; adopt only what passes.

**Dashboard pages**

- Today: trade cards, regime status, data freshness
- Portfolio: open trades, open risk, sector exposure, distance to stop and target
- Performance: equity curve, drawdown, win rate, expectancy, profit factor by setup, shown before and after tax
- Journal: trade log with filters, mistakes report
- Backtest lab: run and compare rule versions
- System health: last run, failures, data gaps

## Daily workflow and operations

The system does the heavy work after market close; your active time is about 20 minutes a day.

| Time (IST) | System | You |
| --- | --- | --- |
| 4:30 PM | Download prices, actions, flows; validate data | — |
| 5:00 PM | Regime check, screening, scoring (ML ranking once active) | — |
| 5:30 PM | News agent and sentiment on shortlist; risk engine builds trade cards | — |
| 6:00 PM | Telegram alert with trade cards and open-trade updates | Review cards, read AI reasons (10 min) |
| 8:00 AM | Fetch overnight news, re-check flags | Check global cues |
| 9:20 AM | Live price check vs entry zone | Place orders with stop loss (GTT/OCO) in broker app; skip gaps |
| 3:30 PM | Update open trades, trailing stops | Log fills (or import tradebook) |
| Weekend | Weekly stats and AI journal summary | Review (30 min) |

**Operational safeguards**

- Every job logs to a file and sends a Telegram alert on failure; no alert by 6:15 PM means check the system.
- Nightly backup of the database to cloud storage.
- Secrets (API keys) kept in a .env file, never in code or Git. On a laptop, FastAPI listens on localhost only; before moving to a VPS, add login (JWT or OAuth), HTTPS, a firewall, and read-only broker API keys.
- Unit tests for position sizing, stop and target maths, and cost calculation must pass before any code change is used.
- Use GTT or OCO orders in the broker app so stops work even when you are away.

## Roadmap and go-live criteria

The build takes about 12 weeks to a working system, then 3 months of paper trading before any real money.

&#91;embedded content: build roadmap · 5 phases, 4 gates\]

Each gate must pass before the next phase starts; a failed gate sends you back to fix the rules, not forward with hope. Real money starts small, and capital grows only while live results stay within the backtest's range.

**First tasks**

- [ ] Set up the Python project with the module layout, SQLite and unit-test framework
- [ ] Download 5+ years of NSE bhavcopy data and pass the data check
- [ ] Build the regime gate, trend pullback screener and risk engine, with unit tests for sizing and costs
- [ ] Backtest the trend pullback setup with costs and walk-forward testing
- [ ] Decide from the result: continue to the AI layer and React dashboard, or revise the setup

## Risks and safeguards

The biggest risks are a strategy with no real edge and breaking your own rules; the system is designed to expose both early.

| Risk | Effect | Safeguard |
| --- | --- | --- |
| No real edge | Steady losses | Walk-forward pass criteria and paper trading before real money |
| Overfitting | Great backtest, poor live results | Parameter stability test, out-of-sample only, quarterly changes only |
| Bad or missing data | Wrong signals | Validation rules, backup source, stale-data block |
| Overnight gaps and lower circuits | Loss bigger than 1R | Event filter, liquidity filter, total open-risk cap of 5% |
| Correlated positions | Several stops hit together | Sector cap of 2, regime filter |
| Regime change | Setup stops working | Regime gate, drawdown brake, per-regime tracking |
| AI misreads news | False flags or missed risks | LLM limited to filtering, structured output, human review of shortlist |
| Position sizing bug | Oversized loss | Unit tests, 20% per-stock cap, sanity check on every card |
| Your own discipline | Moved stops, chased entries | Mistake tags in journal, weekly review, GTT/OCO orders |
| Small capital (₹10,000) | Costs eat profits | Treat the first 50 live trades as practice; the cost filter will skip many trades at this size, because fixed charges such as the depository charge on each sale weigh heavily on a ₹100 risk; scale capital only after pass criteria hold live |

This plan is a personal research and decision-support tool, not financial advice. No system removes the risk of loss; trade only money you can afford to lose.
