# Swing Edge: Step-by-Step Build Steps

Based on `AI Swing Trading Helper Professional Build Plan.md`.
Rule: finish each step's **Done when** check before moving on. A failed gate means fix, not skip.

Timeline: about 12 weeks to build, then 3 months of paper trading, then small real money.

---

## Roadmap (big phases)

Phase 1 → Phase 1.5 (basic live alerts) → Phase 2 (AI decision engine) → Phase 3 (full real-time system). Risk formulas never change between phases.

These roadmap phases (1, 1.5, 2, 3) are not the numbered build phases (0–8) further down; the table maps one to the other.

| Big phase | What | Where |
|---|---|---|
| **Phase 1: core system** | Setup, data, signals + risk, backtest (Gates A, B), daily pipeline + Telegram + journal, React dashboard | This file, Phases 0–5 below |
| **Phase 1.5: basic alerts** | ✅ Built 2026-12-13. Rewritten for v2 momentum: evening digest + morning order reminder, holding crash, regime change, buffer watch, events, drawdown, system problems (end-of-day data, no live feed in v1) | `docs/phase-1-5-basic-alerts.md` |
| **Phase 2: AI decision engine** | Approved 2026-12-13 (ADR 0006); step 2 news collector built. For v2 momentum: news + FinBERT (local), LightGBM re-ranker vs plain momentum (Gate AI-1), Gemini free-tier news check in shadow mode (Gate AI-2), card explainer | `docs/phase-2-ai-decision-engine.md` (replaces Phase 6 below) |
| **Phase 3: full real-time system** | Go live-service with WebSocket ticks, breaking-news alerts, React push notifications, optional intraday module | "Roadmap Phase 3" section near the end of this file |

Paper trading (Phase 7, Gate C) and go-live (Phase 8, Gate D) run on top of whatever is built: they start once Phase 1 works, and Phase 2 output may affect live suggestions only after it passes its own validation and paper trading.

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

- [x] **Step 1.1 — Bhavcopy downloader**
- Own `httpx` archive client (ADR 0002), both bhavcopy formats, EQ series, raw cache in `data/raw/`, resumable.
- Command: `uv run swing-edge data load --start 2015-01-01` (`--what prices|indices|delivery|all`)
- Done when: 10 years of daily rows in DB.
  - Note: first full run loaded 2015-01-01 → 2020-07-10 (2.05M rows, 2,771 symbols), then stopped on 2020-07-13: that file dates rows as `13-Jul-20`. Fixed (both date formats; any parse error now fails only its day). Resume + indices + delivery + adjust + universe running as one job; log in `data/pipeline.log`.

- [x] **Step 1.2 — Corporate actions + adjustment** (ADR 0003)
- NSE corporate actions (primary) > yfinance (only for unexplained gaps) + gap check + `data/manual/corp_actions.csv`. Future ex-dates are ignored until they take effect.
- Factors stored per row (`adj_factor`); `get_candles(..., adjusted=True)`. Unexplained gaps → `data/review/corp_action_suspects.csv`.
- Command: `uv run swing-edge data adjust`
- Done when: test on 3 known split stocks shows smooth adjusted chart.
  - Note: code done and tested. NSE parser checked on the real 2015, 2023 and 2024 files: every equity split and bonus parsed, no false matches. Real run waits for the full price download. Then review the suspects CSV.
  - Note: the board-meetings endpoint works without a session, so the event filter is backtested (Step 1.6, ADR 0003).

- [x] **Step 1.3 — Index, VIX, delivery data**
  - Note: ticked 2026-12-14 (housekeeping). Indices + VIX loaded 2015 → today (gaps backfilled from yfinance); delivery 2015 → 2026-12 (5.1M rows); FII/DII and bulk/block deals collected daily by `daily` (flows step).
- `ind_close_all` (all indices + India VIX, old "CNX" names mapped to canonical) and MTO delivery files, 2015 → today.
- FII/DII (public API) and bulk/block deals (archive CSV) give the latest day only: collect them daily from Phase 4 (Step 4.1). No history, so they are not used in the backtest (ADR 0003).
- Command: `uv run swing-edge data load --what indices --start 2015-01-01` (and `--what delivery`)
- Done when: each table has history and a daily update function.
  - Note: code done and tested. Real download after prices finish (shares the 1 request/s limit).

- [x] **Step 1.4 — Universe builder**
- Point-in-time, per day: 20-day average turnover ≥ ₹20 cr (non-traded days count as 0, at least 15 traded days), traded that day, raw close ≥ ₹50 (ADR 0003). Stored in `universe_daily`.
- Command: `uv run swing-edge data universe --start 2015-01-01`
- Done when: `universe(date)` returns list for any past date.
  - Note: code done and tested (including a no-look-ahead test). Real run after the price download.

- [x] **Step 1.5 — Validation**
- Checks: universe stock missing a candle (warning; >5% of universe = blocking), adjusted move >20% (warning), NIFTY 50 / INDIA VIX missing (blocking), yfinance close gap >0.5% on a 30-stock seeded sample (warning; >10% of sample = blocking), stale data (blocking).
- Commands: `uv run swing-edge data validate` (latest day, exit 1 if blocking) and `--start 2015-01-01` (range summary for Gate A). Issues CSV in `data/review/`.
- Done when: validation report runs and blocks signals if data is stale.
  - Note: code done and tested. Real run after the data job finishes. Upstox can replace yfinance as the backup source later.

- [x] **Step 1.6 — Events + fundamentals**
- Events: NSE board meetings (results / other) with announcement time + ex-dates from NSE corporate actions; `blocking_events(symbol, window, as_of)` only counts events known by the setup day. Command: `uv run swing-edge data events --from-year 2015`.
- Fundamentals: weekly dated yfinance snapshot (ROE, D/E, sales & profit growth, sector, industry) for the latest universe; `latest_known(symbol, day)`. Command: `uv run swing-edge data fundamentals`. No pledge % from Yahoo. Screener import and XBRL backfill later (ADR 0003).
- Done when: `has_event(symbol, start, end)` and `fundamentals_asof(symbol, date)` work.
  - Note: code done and tested (as `blocking_events` and `latest_known`). Real 2024 board-meeting file checked: ~10,000 events, results announced a median 8 days ahead. Two new migrations (events, fundamentals) to apply after the data job; then run `data events` and `data fundamentals`.

> **GATE A PASSED (approved by the user 2026-12-12):** 2016-01-01 → 2026-12-11, 2,712 trading days, missing universe candles **0.036%** (351 / 972,232), **0 blocking days**, 154 big-move warnings. Splits smooth (RELIANCE 2017/2024, HDFCBANK 2019, INFY 2018: raw 0.50× → adjusted 0.99×). Adjust: 1,543 actions (655 auto from split-like gaps), 1,695 crash-like gaps kept, 653 unclear (68 in universe stocks). Universe without ETFs: median 284/day. Open: delivery download (stopped at 2017; Step 1.3 not ticked), F&O ban download.
>
> **GATE A — Data check:** 5+ years clean, adjusted data for full universe, < 1% missing days.
> Fail → fix data. Nothing else matters until this passes.

---

## Phase 2 — Signal and risk engine (Weeks 3–5)

- [x] **Step 2.1 — Indicators**
- Own pandas code (`domain/market/indicators.py`): SMA 10/20/50/200, RSI 14 and ATR 14 (Wilder), 20-day volume average, 10-day swing low, 20-day high, 63-day return. `pandas-ta` is a dev dependency used only to cross-check.
- Done when: unit tests match known values on a sample stock.
  - Note: done 2026-12-12. Matches pandas-ta to 1e-6 after warm-up; no-look-ahead test. ASSUMPTION confirmed by the user 2026-12-12: "recent swing low" = lowest low of the last 10 bars. Spot-check on real adjusted data after the data job.

- [x] **Step 2.2 — Gate 1: Market regime**
- Bullish / Neutral / Bearish from Nifty DMAs + VIX (`domain/market/regime.py`; order: bearish, bullish, else neutral; missing input = no regime = no trades). Command: `uv run swing-edge signals regime --start 2016-01-01` (CSV in `data/review/`).
- Done when: regime history plot looks right for 2020 crash and 2022 sideways.
  - Note: done 2026-12-12 on real data to 2024-07: 2020 Mar–Jul bearish (crash, VIX > 24), then neutral; 2022 mixed bearish/neutral. FII/DII not used in v1 (user decision). Data gap: NSE's archive lacks index files for 54 trading days in Mar–Jun 2015 (+4 NIFTY / 6 VIX days later), so the regime starts Jan 2016. Proposed fix: backfill missing index days from yfinance (^NSEI, ^INDIAVIX), the spec's backup source.

- [x] **Step 2.3 — Gate 2: Liquidity + quality filter**
- Turnover, price, F&O ban, ASM/GSM, fundamentals rules (`domain/signals/quality.py`).
  - Note: done 2026-12-12. Liquidity = point-in-time universe. F&O ban: daily NSE archive files from 2015 (`data load --what fno-ban`), backtestable. ASM/GSM: current lists only (public API), collected daily by `data surveillance`; unknown history is skipped, not guessed. Fundamentals: live only (`check_fundamentals=False` in backtests). Yahoo growth is latest-quarter YoY, an approximation of "positive over 4 quarters"; pledge % unknown from Yahoo (checked only when known). User decision: sector "Financial Services" (banks/NBFCs) is exempt from the D/E rule (`DEBT_EXEMPT_SECTORS`).

- [x] **Step 2.4 — Gate 3: Trend pullback setup (only this one in v1)**
- Above 50 & 200 DMA, pull back to 20 DMA, RSI 40–50, close above prior day high.
- Output: list of `Signal` objects.
  - Note: done 2026-12-12 (`domain/signals/trend_pullback.py`, vectorised, no look-ahead, feature snapshot per signal). ASSUMPTIONS confirmed by the user 2026-12-12: pullback = within the 5 bars before T; "to the 20 DMA" = low within 1% above it (or below); RSI 40–50 = lowest RSI during that window; one signal per pullback (no repeat within 5 bars). Real-data count (raw prices, no splits): MARUTI / HINDUNILVR / ASIANPAINT ≈ 5 signals per stock per year.

- [x] **Step 2.5 — Gate 4: Event filter**
- Drop if results / board meeting / ex-date in hold window. (News part comes in Phase 6.)
  - Note: done 2026-12-12 (`domain/signals/event_filter.py`). Window = signal day T to the 10th weekday after T + 1 weekday holiday slack; only events announced by T count. News flag and 5-day sentiment are optional inputs, skipped when unknown (threshold −0.5 is a placeholder for the AI phase). ASSUMPTION confirmed by the user 2026-12-12: one weekday of holiday slack. Real-data check after `data events` runs.

- [x] **Step 2.6 — Gate 5: Score 0–100**
- Technical 45%, relative strength 20%, fundamentals 20%, smart money 15%. Top 3–5 pass on.
  - Note: done 2026-12-12 (`domain/signals/scoring.py`). Missing parts drop out and the rest rescale (backtest: no fundamentals). Sub-scores are straight lines between two points in `ScoreSettings` (ASSUMPTIONS confirmed by the user 2026-12-12): technical = mean of trend (0–20% above 200 DMA), entry (0–5% above 20 DMA, nearer is better), volume (0.8–2.0× average), ATR % (5% → 1.5%, calmer is better); relative strength = 3-month return minus Nifty's (−10% → +20%); fundamentals = mean of ROE (12 → 30%), sales and profit growth (0 → 30%), D/E (1 → 0); smart money = delivery % vs 20-day average (0.8 → 1.5×). Top 5.

- [x] **Step 2.7 — Risk engine (unit-test heavy)**
- Stop: tighter of swing low or entry − 1.5×ATR, max 8%.
- Target: 2R. Time stop: 7 days.
- Qty = risk / (entry − stop), floor, cap 20% capital.
- Cost model: STT, exchange, GST, stamp duty, DP charge, 0.1% slippage each side. Cost filter.
- Portfolio caps: 5% open risk, 5 positions, 2 per sector, weekly 3% loss stop, drawdown brake.
- Output: `TradeCard`.
- Done when: 100% test coverage on `risk/`, including edge cases (tiny capital, zero qty, gap past stop).
  - Note: done 2026-12-12 (`domain/risk/`: settings, costs, sizing, portfolio, exits, engine; 100% coverage, hypothesis invariants). Four ASSUMPTIONS in `RiskSettings`, **confirmed by the user 2026-12-12**: (1) "below swing low" = one tick below; (2) 8% max stop clamps rather than rejects; (3) entry zone = close → close + 0.25 ATR, skip above close + 0.5 ATR; (4) cost filter counts charges only: with slippage included, every trade fails the 0.3% rule (STT + slippage ≈ 0.44% of value).

---

## Phase 3 — Backtest and validation (Weeks 5–7)

- [x] **Step 3.1 + 3.2 — Event-driven backtester** (merged; no vectorbt, ADR 0004)
  - Note: ticked 2026-12-14 (housekeeping). Built and run on real data for all three swing setups (all failed Gate B) and for momentum v2 (`run_momentum`, passed Gate B v2).
- Day-by-day loop that calls the same domain rules as live: gates 1–5, risk engine, gap-aware exits, time stop, costs. Signal on T, fill at T+1 open (skip above `skip_above` or at/below stop).
- Done when: trade list + expectancy, profit factor, max DD report on real data.
  - Note: engine core done and tested (`application/backtest/engine.py`, `domain/journal/stats.py`). v1 exits fully at 2R (trailing = later variant); ASSUMPTION to confirm: safety exit after 15 trading days. Next: data loader from the DB + `backtest run` command; real run needs adjusted prices + universe from the data job.

- [x] **Step 3.3 — Validation suite**
  - Note: ticked 2026-12-14 (housekeeping). Walk-forward, regime split, Monte Carlo and ±20% stability built and used for every Gate B decision; the lab (ADR 0007) adds the deflated Sharpe.
- Walk-forward (tune 3y, test 1y, roll) → `backtest walk-forward`.
- Regime split report → printed by `backtest run` and `walk-forward`.
- Monte Carlo 1,000 reshuffles → 95th pct drawdown and losing streak.
- Parameter ±20% stability grid → `backtest stability`.
  - Note: code done and tested 2026-12-12 (`walk_forward.py`, `domain/journal/validation.py`, injectable `PullbackParams`). Variants = base + each setup setting ±20% (8); overfitting guard raises the expectancy bar to 0.4R above 20 variants. Real runs after the first backtest.

> **GATE B, trend pullback: FAILED (2026-12-12).** Full period 2016 → 2026-11: 1,265 trades, −0.04R, PF 0.93, MC 95% DD 69%, profitable only in neutral (+0.08R). Walk-forward OOS 2019–2026: 806 trades, −0.08R, PF 0.86. Stability: flat negative across ±20% (no edge, not overfit). Costs ≈ 0.12R/trade (median stop 4%). Pullback does not go live. User chose next: test the breakout setup on its own.
>
> **GATE B, breakout: FAILED (2026-12-12).** Full period: 867 trades, −0.10R, PF 0.83, MC 95% DD 71%. Walk-forward OOS 2019–2026: 580 trades, −0.23R, PF 0.65. Stability: negative across ±20%. Before costs +0.02R; costs 0.12R/trade (median stop 4.1%). 49% of trades stopped out at −1.14R. Note: the "profitable in 2 of 3 regimes" criterion cannot apply to a bullish-only setup.
>
> **Exit/stop study (2026-12-12, in-sample 2016 → 2026-11, 7 variants per setup):** every variant is negative after costs. Pullback best: no time stop −0.010R (before costs +0.106R); breakout best: half at 2R + trail −0.032R (+0.091R). Wider stops halve the stop-out rate but shrink the edge before costs to ~0. Conclusion: exits are not the main problem; the entry signals carry at most ~0.1R before costs, below the ~0.12R cost per trade. Variants logged: pullback 15 (8 stability + 7 study), breakout 14.
>
> **GATE B, RS leader: FAILED (2026-12-12).** Full period: 937 trades, −0.22R, PF 0.69, MC 95% DD 93%. Walk-forward OOS 2019–2026: 590 trades, −0.11R, PF 0.83. Stability: −0.03R to −0.25R. Sector condition left out (no survivorship-free sector source).
>
> **Summary: all three spec setups fail Gate B** (pullback −0.08R, breakout −0.23R, RS leader −0.11R out-of-sample), and 14 exit/stop variants are negative. Short holds with tight stops leave ≤ ~0.1R before costs vs ~0.12R costs. Next direction is the user's decision (strategy rethink, infrastructure, or both).
>
> **GATE B v2, monthly momentum (ADR 0005), 2026-12-12: 3 of 4 checks pass, drawdown fails.** In-sample 2016 → 2026-11: CAGR 22.0% vs Nifty 200 12.2%, Sharpe 1.03 vs 0.80, max DD 44.1%, MC 95% DD 38.5%, turnover 7.4×/yr. **Walk-forward OOS 2019–2026: CAGR 16.6% vs 12.6%, Sharpe 0.89 vs 0.79, max DD 29.5% vs 38.2%, profitable 7/8 years; MC 95% DD 33.9% (needs < 30%) → FAIL.** Stability ±20%: all variants CAGR 16–22%, Sharpe 0.81–1.03 (no cliff); lookback +20% has the lowest DD (30.5%). Variants logged: 7. Next: a drawdown-control variant (user decision).
>
> **GATE B v2 PASSED (relative drawdown, ADR 0005 amendment), **APPROVED by the user 2026-12-12.** Walk-forward 2019–2026: CAGR 16.5% vs Nifty 200 12.6% (+3.8%), Sharpe 0.89 vs 0.79, MC 95% DD 33.4% vs benchmark 40.1%, profitable 7/8 years, max DD 29.5% vs 38.2%.
>
> **GATE B — Backtest pass:** OOS expectancy > +0.3R, PF > 1.4, > 200 trades, MC 95% DD < 20%, profitable in 2 of 3 regimes.
> Fail → revise setup and retest. Do not build UI or AI on a setup with no edge.

---

## Phase 4 — Daily pipeline, API, alerts (Weeks 7–8)

- [x] **Step 4.1 — Daily job chain**
  - Note: ticked 2026-12-14 (housekeeping). `swing-edge daily` runs data → validate → paper → card + reasons → alerts → flows → fundamentals → news → sentiment → news check → AI picks → AI plan, logged in `job_runs`; scheduling by launchd (`make schedule-install`, the user runs it). No 8:00 AM news recheck or 3:30 PM update: v2 is monthly, and the 8:45 AM `morning` reminder covers fill days.
- 4:30 PM data → validate → 5:00 PM signals → 5:30 PM risk/cards → 6:00 PM alert.
- 8:00 AM news recheck, 3:30 PM open-trade update.
- Daily collectors for FII/DII (`api/fiidiiTradeReact`) and bulk/block deals (`bulk.csv`, `block.csv`): latest day only, so start them early.
- Weekly fundamentals snapshot job (point-in-time history of our own, ADR 0003).
- APScheduler (or cron). Every run logged in `job_runs`.
  - Note: data part done 2026-12-12: `swing-edge daily` runs load → symbols → adjust → universe → events → surveillance → validate, stops at the first failure or blocking check, logs every step (`swing-edge jobs`). Done since: FII/DII + bulk/block collectors (`flows` step), weekly fundamentals step, launchd schedule template (`make schedule-install`, weekdays 18:30, not installed by Claude). v2 monthly rebalance cards and paper fills are in the chain (`paper_fill`, `rebalance` steps).

- [x] **Step 4.2 — Telegram bot**
- Send trade cards, open-trade updates, failure alerts.
- Done when: failed job → Telegram message within 1 min.
  - Note: done 2026-12-12: `swing-edge daily` sends its summary (OK / STOPPED + failing step + backup) right after the chain; needs `SWING_TELEGRAM_BOT_TOKEN` and `SWING_TELEGRAM_CHAT_ID` in `.env`. Card messages come with v2 rebalance cards.

- [x] **Step 4.3 — Journal backend**
- Log trades (plan + actual), mistake tags, skipped signals with "would have" result.
- Broker tradebook CSV import.
  - Note: v2 version done 2026-12-12: `journal add` / `journal list` log real fills against a card (note field for mistakes); daily `paper_mark` saves paper equity; `paper report` = Gate C (paper vs backtest on the same days vs Nifty 200, real-fill slippage vs card). Gate C v2 criteria confirmed by the user 2026-12-13 (domain/portfolio/gate_c.py). Tradebook CSV import still to do (needs a sample file from the broker).

- [x] **Step 4.4 — FastAPI**
- Endpoints: `/today`, `/regime`, `/portfolio`, `/trades`, `/performance`, `/health`, `/backtest`.
- Localhost only. `.env` for secrets.
- Done when: `/docs` OpenAPI page shows all routes, tests pass.
  - Note: done 2026-12-13 for v2: `swing-edge api` serves `/health`, `/regime`, `/paper/status`, `/paper/card`, `/paper/equity`, `/journal/fills` on 127.0.0.1 only, read-only; money as strings. `/docs` tested.

- [x] **Step 4.5 — Backup**
- Nightly SQLite copy to cloud storage.
  - Note: done 2026-12-12: `swing-edge backup` (SQLite online backup, keeps 7) and after every `daily` run, into `data/backups/`. Copying to cloud storage is the user's choice (e.g. a synced folder).

---

## Phase 5 — React dashboard (Weeks 8–10)

- [x] **Step 5.1 — Scaffold**
- Vite + React + TypeScript, Tailwind + shadcn/ui, TanStack Query, generate API types from OpenAPI.
  - Note: done 2026-12-13 (TypeScript pinned to 5.9 for openapi-typescript; shadcn not added: plain Tailwind components were enough).

- [x] **Step 5.2 — Pages**
  - Note: done 2026-12-13 for v2: Today (regime, data date, rebalance card), Portfolio (stat tiles + holdings), Performance (paper vs Nifty 200 rebased to 100: one axis, validated palette, legend + end values, tooltip, table view), Journal (fills), System health (job log, status as text + colour). Backtest lab not built (CLI covers it). `make web-dev` + `make api`.
- Done when: full daily flow works from browser without touching code.

---

## Phase 6 — AI layer (Weeks 10–12)

> **Superseded by `docs/phase-2-ai-decision-engine.md`** (rewritten 2026-12-13 for v2 momentum: news + FinBERT, LightGBM re-ranker, Gemini news check in shadow mode). Open points are listed at the end of that file. The steps below stay as the news/LLM groundwork.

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

## AI strategy lab (ADR 0007, research only)

Plan and design: `docs/phase-ai-strategy-lab.md`. Never feeds live cards.

- [x] **Step L0 — Branch + open points** answered (sector groups, limits, news block, baseline)
  - Note: done 2026-12-13 on branch `phase-lab`; answers in ADR 0007 (no sector, limits as proposed, news block after 95% FinBERT coverage, baseline = momentum v2).
- [x] **Step L1 — `domain/lab/spec.py`** — Done when: invalid specs raise typed errors, hash stable
  - Note: done 2026-12-13. Grouped specs score per group only (top-level blocks empty); hash ignores name/idea and block/filter order. 16 tests.
- [x] **Step L2 — `domain/lab/score.py`** — Done when: MOM_6_1-only spec ranks like `momentum_scores`; no look-ahead test
  - Note: done 2026-12-13. Reuses `stock_feature_panels` (made public in `domain/ai/dataset.py`). A vol group under 50 stocks is z-scored against the whole universe (merge). News and results panels raise `MissingDataError` until loaded. 8 tests.
- [x] **Step L3 — `scores` hook in `MomentumConfig`** — Done when: v2-as-spec equity = plain v2 equity
  - Note: done 2026-12-13. `MomentumConfig.scores` replaces the momentum panel; `lab_data.lab_inputs_from(BacktestData)` builds lab inputs from the same bars. Test: 30-stock random market, 4 years, equity, costs and exits identical.
- [x] **Step L4 — Gate (deflated Sharpe) + walk-forward** — Done when: DSR worked example + gate table tests pass
  - Note: done 2026-12-13. `domain/lab/gate.py` (expected max Sharpe by luck, DSR, `lab_gate` = v2 Gate B + beats v2 + DSR ≥ 0.95 + stable). `lab_validation.py`: ±20% variants (clamped, duplicates dropped), walk-forward on the v2 windows with v2 baseline, `lab_checks` builds the gate table. Worked example: monthly Sharpe 0.2 over 96 months = 0.973 alone, 0.648 after 10 trials.
- [x] **Step L5 — Trial log + 50/quarter budget** — Done when: 51st counted trial refused
  - Note: done 2026-12-13. `domain/lab/trials.py` (quarter, budget rule, `TrialBudgetError`), `CsvTrialLog` at `data/review/lab_trials.csv`, `trial_counts` / `trials_used`. A re-run of a spec already counted this quarter (same hash) and the baseline are not counted.
- [x] **Step L6 — CLI `lab run / trials / baseline`** — Done when: real baseline matches v2 Gate B numbers
  - Note: done 2026-12-13. `lab example / run / baseline / trials` (`entrypoints/cli/lab.py`), `strategy_lab.py` (news-mood and results-soon panels, 95% coverage rule, `run_lab_trial`). Real baseline 2019–2026: every year equals plain momentum (CAGR 17.2%, Sharpe 0.91, max DD 34.5%; the Gate B report's 16.5% included lookback-variant selection). Bar for new ideas: beat 17.2%.
- [x] **Step L7 — LLM proposer (Gemini → Ollama)** — Done when: recorded-response tests; LLM down → clear message
  - Note: done 2026-12-14. `domain/lab/propose.py` (catalogue, limits, earlier names; never results), strict `parse_spec` / `LlmStrategyProposer`, `propose_spec`, `lab propose "idea"` saves the spec with `proposed_by`; `lab run` logs such specs as LLM trials. No model / model down → clear message with the manual path.
- [x] **Step L8 — Trial report + docs** — Done when: user ran one idea end to end
  - Note: done 2026-12-14. `domain/lab/report.py` + `report_markdown`; every `lab run` saves `data/lab/reports/<hash>-<time>.md` (verdict, spec vs v2 vs Nifty, year by year, gate table, spec JSON). One idea already ran end to end (v2 + 20% stop: FAIL).
- [x] **Step L9 — Guard ideas (user, 2026-12-14)**, each as lab blocks/filters, judged by the lab gate:
  - Note: done 2026-12-14. Real trials (OOS 2019–2026, v2 = 17.2% CAGR, Sharpe 0.91, DD 34.5%): pump filter 13.4% / 0.76 / 32.3% FAIL; breadth guard 14.6% / 0.80 / 39.4% FAIL; **rising-VIX guard 18.5% / 1.05 / 22.0%: all 7 checks pass, CANDIDATE** (DSR 0.986 after 4 trials). Candidate only: next is forward paper tracking next to v2; going live needs its own ADR and the user's approval.
  - Pump filter: drop stocks whose recent rise shows the pump pattern: a big one-day jump, a volume burst (volume many times its 20-day average) and low delivery % (mostly same-day trading); delivery history from 2015
  - Market-fall early warning: breadth (share of the universe above its 200-day average) falling, or VIX rising, added to the weak-market rule; tested on 2019–2026 like any rule (not a crash forecast)
  - ASM/GSM exclusion at buy time: live only (NSE has no history of the lists), so not testable. **Added 2026-12-14 as a risk rule (user):** no new buys of stocks on NSE's surveillance lists that day (card, AI picks, AI plan); held stocks are kept and alerted; skips noted on the card and logged; unknown list = nothing skipped (warning).

---

## AI trade plan (ADR 0009)

- [x] **Step T1 — Advice notes (A)** — Done when: picks carry timing/size/stop/hold notes, stored and shown; formula values unchanged
  - Note: done 2026-12-13. `PickAdvice` (timing now/wait, size normal/smaller, stop idea in words, hold idea), strict parsing, stored in the list JSON, shown in Telegram/CLI/dashboard. Scorecard measures each advice value (`advice_summary`). Plan values untouched.
- [x] **Step T2 — Lab exit/size rules (B)** — Done when: spec has stop %, hold months, size mode; defaults reproduce v2 exactly; trailing stop gap-fill test
  - Note: done 2026-12-14. `MomentumConfig.stop_pct / rebalance_every / size_mode`; spec `stop_pct` (10–30%), `hold_months` (1–3), `size_mode` (equal | inverse_vol); new fields enter the hash only when not default (baseline hash unchanged). Tests: gap below the stop fills at the open; defaults identical; 2-month hold trades less; inverse-vol falls back to equal until 60 days of history. First real trial: v2 + 20% trailing stop (`data/lab/ideas/v2_stop20.json`).
- [x] **Step T3 — AI full plan model + limits (C)** — Done when: out-of-bounds size/stop/hold/entry rejected; totals ≤ 100%
  - Note: done 2026-12-14. `domain/ai/plan.py` (PlanLine, AiPlan, Entry next_open | skip, limits, `stop_price` by formula rounded down to 5 paise, prompt, text), strict `parse_plan` / `LlmTradePlanner` (any break rejects the whole answer, never clipped), `TradePlanner` / `PlanRepository` ports.
- [x] **Step T4 — Plan simulator + scorecard (C)** — Done when: stop at next open (gap at open), multi-month holds, weights, costs; tested on fixtures
  - Note: done 2026-12-14. `domain/ai/plan_sim.py` (fixed stop below the fill, sell at the next open on a close below it; hold to the first plan fill ≥ N months later; weights of current value capped by cash; held stocks not bought twice; open positions marked at the last close) and `application/use_cases/ai_plans.py` (`make_plan`, `plan_scorecard` vs Nifty 200). SQL storage comes in T5.
- [x] **Step T5 — Wiring + dashboard (C)** — Done when: `ai plan --make/--score`, month-end step, API, dashboard section
  - Note: done 2026-12-14. `ai_plans` table (migration applied), `SqlPlanRepository`, `build_planners`, `ai_plan` step on card days, `ai plan [--make|--score]`, `/ai/plan` + `/ai/plan/scorecard`, "AI full plan (untested)" section on the AI picks page. A real run needs Ollama open or a Gemini key.

---

## Upstox read-only checks (ADR 0010)
- [x] U1. `LivePriceSource` port; Upstox client (Analytics Token, Bearer, rate limit, retry).
- [x] U2. `swing-edge entry-check`: live gap check (5%, same `gap_warnings` rule) of a waiting card; launchd 09:20.
- [x] U3. `UpstoxCloseSource` as the validation backup (yfinance when no token); empty backup now warns.
- [x] U4. First real call with the user's token: confirm the response keys, record a fixture.
  Note: 2026-12-14 real replies match the parsers; closes equal NSE (INFY 1204.0, TCS 2646.6 on 2026-12-11). Fixtures `tests/fixtures/upstox_*.json`.

## v3 "trade on chance" swing (ADR 0011, research next to v2)

Plan: `docs/phase-v3-chance-swing.md`. v2 stays live. Nothing live from v3 before Gate v3.

- [x] **Step S1 — Domain: triggers + exits** — Done when: trigger blocks (20-day high + volume, pullback turn) and exit rules (stop 8–15%, goal R, time stop, gap fills at open) pass unit + hypothesis tests; no look-ahead test
  Note: done 2026-12-15 (`domain/chance/triggers.py`, `exits.py`, 21 tests). Next: S2.
- [x] **Step S2 — Backtester "enter any day"** — Done when: fixture backtest matches hand-worked trades; spec risk limits enforced
  Note: done 2026-12-15 (`application/backtest/chance.py`, `domain/chance/plan.py`). **Blocker for S7:** with Rs 1 lakh the spec cost filter (fees > 0.3% of value) rejects every v3 buy; backtest uses Rs 10 lakh. User to choose v3 paper capital. Next: S3.
- [x] **Step S3 — Lab v3 spec + baseline trial** — Done when: `lab run` on a v3 spec; baseline v3 logged and counted
  Note: done 2026-12-15 (`swing-edge chance run`). **Baseline v3 FAILS:** OOS CAGR 2.7% vs v2 17.4%, Sharpe 0.35 vs 0.92, max DD 15.0% vs 34.5%; 4 of 5 checks fail. Report in `data/lab/chance/`.
- [x] **Step S4 — Upstox minute loader + cache** — Done when: recorded fixture test; never fetches a cached day twice
- [x] **Step S5 — Buy-time test (2022+ minute bars)** — Done when: report after slippage for (a) 9:15 vs later morning rules, (b) late buy at any time of day for yesterday's signal, (c) live intraday signal (trigger crossed during the day) vs waiting for the close (user, 2026-12-15)
  Note: done 2026-12-15 (`chance buy-time`). No rule helps enough; in sample only.
- [ ] **Step S6 — Gate v3 report** — Done when: numbers shown to the user, user decides
  Note: report shown 2026-12-15: all four v3 rule sets FAIL (best 3.0% vs v2 17.4%, numbers after the engine fix). Waits for the user's decision (advice: stop v3).
- [x] **Step S7 — v3 paper lane (user, 2026-12-15: run it in parallel as research although Gate v3 failed)** — Note: done 2026-12-15. The paper account is the one v3 simulator replayed from its start date (`application/use_cases/chance_paper.py`), so there is one copy of the rules and no live state. CLI `chance paper-init|paper|switch`; API `/v3/book`, `/v3/switch`; dashboard tab "v3 chance"; lane row. No 9:15 watcher, no entry-check for v3 (not built). **Finding: at Rs 1 lakh v3 buys nothing** (zero shares / cost rule); Rs 10 lakh took 5 trades in 70 days. Account not opened yet: the user picks the capital.
- [x] **Step S8 — "Run check now" button + run at login (user, 2026-12-15)** — Done when: button runs the evening check (local only, own ADR: first API write action); the v3 paper account fills by itself; real trades appear only as suggestions; a card made after the 9:15 open is marked "late"; signals older than the last close are dropped; never places orders. Plus a Start/Stop switch for v3 (user, 2026-12-15): Stop blocks **new buys only**; stop/goal/time exits always run; on/off days are logged so paper can be compared fairly with the backtest
  Note: 2026-12-15 the "Run check now" button, job lock, late flag and run-at-login are built (ADR 0012); the v3 paper account and the Start/Stop switch were added the same day (see S7).

## Phase 7 — Paper trading (3 months)

- Run full system daily. "Place" trades in journal only (or broker paper account).
- Track: trades AI passed vs blocked, real fills vs backtest fills.
- Weekly review, monthly stats.

> **GATE C — Paper pass:** (numbers set 2026-12-15, in code) paper within 2 points of the shadow backtest, real slippage <= 15 bps, >= 95% of trades follow the card, drawdown < 20% (at 20% stop and review), no risk-rule bugs. Twelve months cannot confirm an edge.

---

## Phase 8 — Go live, small

- Start with small capital. Use GTT/OCO stops always.
- First 50 live trades = practice. Scale only if live stays inside backtest range.

> **GATE D — Scale up:** 50+ live trades, expectancy > +0.3R after costs, DD < 15%.

---

## Roadmap Phase 3 — Full real-time system (after roadmap Phases 1.5 and 2)

Moved here from "Later" and from the original v2/v3 plan:
- Go live-service with broker WebSocket ticks (replaces Phase 1.5 polling); Redis Streams or NATS between services
- Go API gateway in front of FastAPI; React points at the gateway
- Breaking-news alerts
- React push notifications
- Optional intraday module (only once the swing system is proven)
- Docker Compose on a VPS (add login, HTTPS and a firewall first)

## Later (only when triggered)

| Add | When |
|---|---|
| Breakout setup, then RS leader | Each passes Gate B on its own |
| PostgreSQL + Timescale | Slow queries or many writers |

---

## This week checklist

- [x] Step 0.1 tools + repo (install uv)
- [x] Step 0.2 core kernel
- [x] Step 0.3 domain models + Step 0.4 persistence
- [x] Step 1.1 full download → 1.2 adjust → 1.3 indices + delivery download (done; ticked 2026-12-14)

---

## Phase: lane compare + borrowed ideas (`docs/phase-compare-and-steal.md`)

- [x] **Step C1 — Lane compare table** — Done when: one table shows v2, AI picks, AI plan on the same maths; empty lane shows "nothing yet". Note: done 2026-12-15 (`/lanes/compare`, AI picks page).
- [x] **Step C2 — Veto lane (ADR 0013, Accepted 2026-12-15)** — Note: done 2026-12-15: remove-only rules and scoring (`domain/ai/veto.py`), LLM adapter, `ai_vetoes` table (migration `c2a8e1f07b3d`; run `swing-edge db upgrade`), `swing-edge ai veto --make/--score`, fourth lane row. Not in the daily job yet; run `ai veto --make` after each card. Also fixed: the AI picks lane now counts its first period.
- [x] **Step C3 — Portfolio risk panel (beta, VaR, CVaR, volatility, correlated pairs; info only)** — Note: done 2026-12-15 (`domain/risk/portfolio_risk.py`, `/paper/risk`, Portfolio page). No sector split: no sector port yet.
- [x] **Step C4 — Peer compare + contradictions line (info only)** — Note: done 2026-12-15. Compares with the sector median on ROE, sales and profit growth, debt, pledge (our fundamentals have no P/E or P/B). The contradictions line is rule-based text, not LLM. `/ai/peers`, Today page panel.
- [x] **Step C5 — OBV and ADX in the lab (research only)** — Note: blocks `adx_14` and `obv_trend_60` added 2026-12-15 (`domain/lab/indicators.py`). No spec uses them yet; any trial must pass the lab gate.
- [x] **Step C7 — AI swing lane, any day (ADR 0014, user 2026-12-15)** — Note: button "Ask AI now" on the AI picks page (`POST /ai/swing/ask`, header `X-Swing-Edge: ai-swing`); table `ai_swing_plans`; paper result by `simulate_plans(swing=True)` (hold ends on its day, max 5 open, 30-day re-buy cooldown); sixth row in the lane table. Not in the daily job (user chose button only).
- [x] **Step C8 — Live paper watch (ADR 0015, user 2026-12-15)** — Note: background watcher in the API process (`entrypoints/live_watcher.py`), polls Upstox LTP every `SWING_LIVE_POLL_SECONDS` (default 10) in market hours; ledger table `live_paper_fills` (lanes `live_v2`, `live_ai_swing`); `/live/status`, `/live/book`; Live tab. The token is set; a read-only price check on 2026-12-15 returned live prices for RELIANCE, INFY and TCS. No paper fill has happened yet (needs a waiting card or a fresh AI swing plan in market hours).
- [ ] **Step C6 — "What growth does the price imply"** — Note: BLOCKED 2026-12-15: we store no free cash flow, shares or market cap, and live yfinance would break the no-look-ahead rule. Needs a new point-in-time source first.
