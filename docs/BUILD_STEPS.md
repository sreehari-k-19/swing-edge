# Swing Edge: Step-by-Step Build Steps

Based on `AI Swing Trading Helper Professional Build Plan.md`.
Rule: finish each step's **Done when** check before moving on. A failed gate means fix, not skip.

Timeline: about 12 weeks to build, then 3 months of paper trading, then small real money.

---

## Phase 0 — Project setup (Week 1)

Folder layout and layer rules: see `docs/ARCHITECTURE.md`. Claude's rules: `CLAUDE.md`.

- [x] **Step 0.0 — Skeleton** (done): folders, `pyproject.toml`, `Makefile`, `.gitignore`, `.env.example`, CI, pre-commit, ADR 0001.

- [x] **Step 0.1 — Tools and repo**
  - Install `uv` (`brew install uv`); it brings Python 3.12. The system Python is 3.9, which is too old.
  - `git init`, branch `phase-0-setup`, `make setup`.
  - Done when: `make check` runs green on the empty package.

- [x] **Step 0.2 — Core kernel** (`core/`)
  - `config.py` (pydantic-settings, reads `SWING_*`), `log.py` (structlog JSON; not `logging.py`, which would shadow the stdlib), `errors.py` (typed errors), `clock.py` (`Clock` protocol + IST market date helpers).
  - Done when: unit tests for config load and market-date helpers pass.

- [x] **Step 0.3 — Domain models**
  - Frozen dataclasses: `Candle`, `Symbol`, `Regime` (`domain/market`), `Signal` (`domain/signals`), `TradeCard`, `Money`/`Quantity` helpers (`domain/risk`), `Trade` (`domain/journal`).
  - Done when: models are typed, immutable and tested; `make check` is green.

- [x] **Step 0.4 — Persistence foundation**
  - SQLAlchemy 2.0 models in `infrastructure/persistence/`. Alembic in `backend/migrations/`.
  - Tables: `symbols`, `prices_daily`, `corp_actions`, `index_daily`, `fii_dii`, `delivery`, `events`, `fundamentals`, `news`, `signals`, `trade_cards`, `trades`, `job_runs`.
  - Ports in `application/ports/` (`PriceRepository` …) plus SQLite repositories.
  - Done when: `swing-edge db upgrade` creates the DB, and integration tests write and read a candle.

  - Note: Phase 0 done 2026-12-12. 88 tests, 100% coverage. Phase 1 in progress (see notes per step).

---

## Phase 1 — Data layer (Weeks 1–3)

- [ ] **Step 1.1 — Bhavcopy downloader**
- Own `httpx` archive client (ADR 0002), both bhavcopy formats, EQ series, raw cache in `data/raw/`, resumable.
- Command: `uv run swing-edge data load --start 2015-01-01` (`--what prices|indices|delivery|all`)
- Done when: 10 years of daily rows in DB.
  - Note: code done and tested; real 2-week run OK (about 1,910 stocks a day). Full 2015 → today download still to run (about 75 min at 1 request/s).

- [ ] **Step 1.2 — Corporate actions + adjustment** (ADR 0003)
- NSE corporate actions (primary) > yfinance (only for unexplained gaps) + gap check + `data/manual/corp_actions.csv`. Future ex-dates are ignored until they take effect.
- Factors stored per row (`adj_factor`); `get_candles(..., adjusted=True)`. Unexplained gaps → `data/review/corp_action_suspects.csv`.
- Command: `uv run swing-edge data adjust`
- Done when: test on 3 known split stocks shows smooth adjusted chart.
  - Note: code done and tested. NSE parser checked on the real 2015, 2023 and 2024 files: every equity split and bonus parsed, no false matches. Real run waits for the full price download. Then review the suspects CSV.
  - Note: the NSE board-meetings endpoint may also work without a session. If so, revisit ADR 0003 at Step 1.6: the event filter could then be backtested.

- [ ] **Step 1.3 — Index, VIX, delivery data**
- `ind_close_all` (all indices + India VIX, old "CNX" names mapped to canonical) and MTO delivery files, 2015 → today.
- FII/DII and bulk/block deals deferred (no archive source, ADR 0003).
- Command: `uv run swing-edge data load --what indices --start 2015-01-01` (and `--what delivery`)
- Done when: each table has history and a daily update function.
  - Note: code done and tested. Real download after prices finish (shares the 1 request/s limit).

**Step 1.4 — Universe builder**
- Point-in-time universe: Nifty 200 + turnover > ₹20 cr, price > ₹50, per date.
- Done when: `universe(date)` returns list for any past date.

**Step 1.5 — Validation**
- Missing candle flag, >20% move check vs corp actions, primary vs yfinance close gap > 0.5% alert, freshness stamp.
- Done when: validation report runs and blocks signals if data is stale.

**Step 1.6 — Events + fundamentals**
- Board meetings / results calendar from NSE/BSE.
- Screener.in weekly CSV import; fallback to yfinance after 3 weeks; 60-day point-in-time lag.
- Done when: `has_event(symbol, start, end)` and `fundamentals_asof(symbol, date)` work.

> **GATE A — Data check:** 5+ years clean, adjusted data for full universe, < 1% missing days.
> Fail → fix data. Nothing else matters until this passes.

---

## Phase 2 — Signal and risk engine (Weeks 3–5)

**Step 2.1 — Indicators**
- `pandas-ta`: SMA 10/20/50/200, RSI 14, ATR 14, 20-day volume avg.
- Done when: unit tests match known values on a sample stock.

**Step 2.2 — Gate 1: Market regime**
- Bullish / Neutral / Bearish from Nifty DMAs + VIX.
- Done when: regime history plot looks right for 2020 crash and 2022 sideways.

**Step 2.3 — Gate 2: Liquidity + quality filter**
- Turnover, price, F&O ban, ASM/GSM, fundamentals rules.

**Step 2.4 — Gate 3: Trend pullback setup (only this one in v1)**
- Above 50 & 200 DMA, pull back to 20 DMA, RSI 40–50, close above prior day high.
- Output: list of `Signal` objects.

**Step 2.5 — Gate 4: Event filter**
- Drop if results / board meeting / ex-date in hold window. (News part comes in Phase 6.)

**Step 2.6 — Gate 5: Score 0–100**
- Technical 45%, relative strength 20%, fundamentals 20%, smart money 15%. Top 3–5 pass on.

**Step 2.7 — Risk engine (unit-test heavy)**
- Stop: tighter of swing low or entry − 1.5×ATR, max 8%.
- Target: 2R. Time stop: 7 days.
- Qty = risk / (entry − stop), floor, cap 20% capital.
- Cost model: STT, exchange, GST, stamp duty, DP charge, 0.1% slippage each side. Cost filter.
- Portfolio caps: 5% open risk, 5 positions, 2 per sector, weekly 3% loss stop, drawdown brake.
- Output: `TradeCard`.
- Done when: 100% test coverage on `risk/`, including edge cases (tiny capital, zero qty, gap past stop).

---

## Phase 3 — Backtest and validation (Weeks 5–7)

**Step 3.1 — Fast research backtest (vectorbt)**
- 2015 → today, all costs, next-day-open fills, gaps past stop filled at open.
- Done when: trade list + expectancy, profit factor, max DD report.

**Step 3.2 — Event-driven backtester**
- Day-by-day loop using the *same* signal + risk code as live. Models portfolio caps exactly.
- Done when: results close to vectorbt (explain any gap).

**Step 3.3 — Validation suite**
- Walk-forward (tune 3y, test 1y, roll).
- Regime split report.
- Monte Carlo 1,000 reshuffles → 95th pct drawdown.
- Parameter ±20% stability grid.

> **GATE B — Backtest pass:** OOS expectancy > +0.3R, PF > 1.4, > 200 trades, MC 95% DD < 20%, profitable in 2 of 3 regimes.
> Fail → revise setup and retest. Do not build UI or AI on a setup with no edge.

---

## Phase 4 — Daily pipeline, API, alerts (Weeks 7–8)

**Step 4.1 — Daily job chain**
- 4:30 PM data → validate → 5:00 PM signals → 5:30 PM risk/cards → 6:00 PM alert.
- 8:00 AM news recheck, 3:30 PM open-trade update.
- APScheduler (or cron). Every run logged in `job_runs`.

**Step 4.2 — Telegram bot**
- Send trade cards, open-trade updates, failure alerts.
- Done when: failed job → Telegram message within 1 min.

**Step 4.3 — Journal backend**
- Log trades (plan + actual), mistake tags, skipped signals with "would have" result.
- Broker tradebook CSV import.

**Step 4.4 — FastAPI**
- Endpoints: `/today`, `/regime`, `/portfolio`, `/trades`, `/performance`, `/health`, `/backtest`.
- Localhost only. `.env` for secrets.
- Done when: `/docs` OpenAPI page shows all routes, tests pass.

**Step 4.5 — Backup**
- Nightly SQLite copy to cloud storage.

---

## Phase 5 — React dashboard (Weeks 8–10)

**Step 5.1 — Scaffold**
- Vite + React + TypeScript, Tailwind + shadcn/ui, TanStack Query, generate API types from OpenAPI.

**Step 5.2 — Pages (in this order)**
1. Today: trade cards, regime, data freshness
2. Portfolio: open trades, open risk, sector exposure
3. Journal: trade log + filters + log-a-fill form + mistake tags
4. Performance: equity curve, drawdown, stats by setup (Recharts), before/after tax
5. System health: last runs, failures, data gaps
6. Backtest lab: run + compare versions
- Charts: TradingView Lightweight Charts with entry / stop / target lines.
- Done when: full daily flow works from browser without touching code.

---

## Phase 6 — AI layer (Weeks 10–12)

**Step 6.1 — News ingest**
- Google News RSS, ET, Moneycontrol, BS feeds via `feedparser`; map headlines to symbols; dedupe.

**Step 6.2 — FinBERT sentiment**
- Score each headline, 5-day time-decay average per stock. Cache per article.

**Step 6.3 — LLM news risk agent**
- Ollama (Qwen/Llama 7–8B) or Gemini free tier. Shortlist only (5–10 stocks).
- Strict JSON output (risk flag, reason, confidence), validated by Pydantic. Fallback to FinBERT only.

**Step 6.4 — Trade explainer + weekly journal reviewer**
- Explainer uses computed numbers only. Never predicts price.

**Step 6.5 — Wire into Gate 4 and trade cards**
- Log every AI output so its value can be measured in paper trading.

---

## Phase 7 — Paper trading (3 months)

- Run full system daily. "Place" trades in journal only (or broker paper account).
- Track: trades AI passed vs blocked, real fills vs backtest fills.
- Weekly review, monthly stats.

> **GATE C — Paper pass:** expectancy within 30% of backtest, no risk-rule bugs, you followed the plan.

---

## Phase 8 — Go live, small

- Start with small capital. Use GTT/OCO stops always.
- First 50 live trades = practice. Scale only if live stays inside backtest range.

> **GATE D — Scale up:** 50+ live trades, expectancy > +0.3R after costs, DD < 15%.

---

## Later (only when triggered)

| Add | When |
|---|---|
| Breakout setup, then RS leader | Each passes Gate B on its own |
| LightGBM ranker | Rules profitable in paper; must add ≥ 0.1R OOS |
| PostgreSQL + Timescale | Slow queries or many writers |
| Go gateway, Docker on VPS | Need it running with laptop off (add auth, HTTPS first) |
| Go live-service + Redis/NATS | Swing proven, want real time |

---

## This week checklist

- [x] Step 0.1 tools + repo (install uv)
- [x] Step 0.2 core kernel
- [x] Step 0.3 domain models + Step 0.4 persistence
- [ ] Step 1.1 full download (running) → 1.2 adjust → 1.3 indices + delivery download
