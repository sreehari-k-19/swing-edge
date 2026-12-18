# Progress log and handover

**Read this first in a new session.** Update it after every step (rule in `CLAUDE.md`).
Newest entries at the top of the log. Keep "Current state" accurate; it is the handover.

---

## Current state (updated 2026-12-15)

**Where we are:** Roadmap Phase 1 built through build Phase 5 (dashboard). Strategy v2 (monthly momentum) passed Gate B; paper trading (Gate C) is ready to start. **Roadmap Phase 1.5 (alerts) built and merged to `main` (PR #6).** **Phase 2 AI plan approved (ADR 0006); step 2 (news collector) built** on branch `phase-2-ai`, uncommitted.

**Data (real DB `data/swing_edge.db`):** prices, indices + VIX, delivery, F&O bans, events, symbols, universe, flows, fundamentals all loaded; first real `daily` ran green. Gate A passed. After pulling this branch run `swing-edge db upgrade` (new table `alerts_sent`).

**Phase 1.5 alerts (docs/phase-1-5-basic-alerts.md):**
- Rules in `domain/alerts/rules.py`; use cases `evening_alerts` / `morning_reminder` in `application/use_cases/alerts.py`; `AlertLog` port + `SqlAlertLog` + `alerts_sent` table.
- `alerts` step in `swing-edge daily` (digest + each urgent alert on its own); `swing-edge morning` (order reminder only when a card waits); launchd 08:45 template, installed with the 18:30 job by `make schedule-install`.
- API `/alerts?days=30`; dashboard Alerts panel on the Today page.
- Buffer watch = within 5 ranks of the exit rank (25 of 30), so it follows the setting.

**Upstox checks (ADR 0010, merged to `main` in PR #12; U4 verified with a real token 2026-12-14):** `swing-edge entry-check` (09:20 live gap check of a waiting card, warns only, 5%); Upstox backup close in `validate`/`daily` (yfinance without a token). Token is in `.env` (`SWING_UPSTOX_ANALYTICS_TOKEN`; expires in 1 year, renew from Developer Apps → Analytics). `make schedule-install` now also installs the 09:20 job.

**Next steps, in order**
1. **Phase 2 build steps 1–8 done.** Step 9 (Gate AI-2 report) needs 6 months of shadow-mode verdicts. Next: merge `phase-2-ai`, start paper trading, add a Gemini key (optional; Ollama `qwen3:8b` installed as backup). Step 6 built; **user:** put a Gemini key in `.env` (`SWING_GEMINI_API_KEY`, from aistudio.google.com) or rely on Ollama. Gate AI-1 failed (re-ranker not used). After the news backfill finishes, run `uv run --group ai swing-edge ai sentiment` to score the history.
2. **Paper trading STARTED 2026-12-14** with Rs 1,00,000 (user choice). Schedule installed 2026-12-14 (18:30 daily, 08:45 morning, 09:20 entry check). First card at the 31 Dec 2026 close; fill on the next trading day (then: `db upgrade`, `paper init --capital 100000`, `make schedule-install`, Telegram keys).
3. First rebalance card at the month-end close (31 Dec 2026); Gate C after 2–3 months with `swing-edge paper report`.
3a. **AI strategy lab (ADR 0007):** branch `phase-lab`. L0–L6 done (spec, scores, hook, gate, trial log, CLI + real baseline 17.2% OOS). ADR 0009 T1–T5 done; lab L0–L9 done. **First lab candidate: v2 + rising-VIX guard** (OOS 18.5% vs 17.2%, Sharpe 1.05 vs 0.91, max DD 22.0% vs 34.5%); not live: needs forward paper tracking, then its own ADR and the user's approval. Research only; does not delay paper trading.
3b. **v3 "trade on chance" swing (proposed 2026-12-15):** plan `docs/phase-v3-chance-swing.md`, ADR 0011 **Accepted** 2026-12-15 (own Rs 1,00,000 paper, spec risk limits kept, stops 8–15% allowed for v3 only). Branch `phase-v3-swing` (uncommitted); steps S1–S7 in BUILD_STEPS. **S1–S4 done; v3 FAILED Gate v3** (see log 2026-12-15). v2 stays; no v3 live parts. **Waits on the user:** drop v3 or try more; read the S5 buy-time result.
4. Open items: **tradebook CSV import: waiting for the user's broker CSV sample (user will give it later; keep on the pending list)**; (needs a broker sample); optional review of 68 unclear gaps in universe stocks.

**Later ideas agreed (not started):** give the AI a short summary of lab results; a knowledge base of our own dated facts (full filing PDFs with sqlite-vec, quarterly results history, journal lessons) after paper trading starts. No generic "trader wisdom" base (cannot be tested; look-ahead risk). Go rewrite rejected: bottleneck is source rate limits, not Python.

**New phase (2026-12-15):** `docs/phase-compare-and-steal.md`; C1, C3, C4, C5 done; C2 done (ADR 0013 accepted; run `db upgrade`, then `ai veto --make`); C6 blocked (no FCF/shares data).

**Health:** `make check` green, 820 tests; `make web-check` green, 20 tests.

---

## Key decisions (details in `docs/adr/`)

| ADR | Decision |
|---|---|
| 0001 | Clean (hexagonal) architecture: domain → application → infrastructure → entrypoints, enforced by import-linter |
| 0002 | Own NSE archive client (httpx), not jugaad-data. Public files and public JSON endpoints only; no cookie/session scraping. `nseindia.com` redirects to `nseindia.in` |
| 0003 | Splits/bonus: manual CSV > NSE corporate actions > yfinance (only for unexplained gaps). Events (results, board meetings, ex-dates) are point-in-time and **backtested**. Fundamentals, FII/DII, bulk/block deals have no history: **not in backtest**, collected from now on. Universe = 20-day avg turnover ≥ ₹20 cr, raw close ≥ ₹50 |

Other agreed points:
- Roadmap: Phase 1 (core) → 1.5 (basic live alerts, `docs/phase-1-5-basic-alerts.md`) → 2 (AI decision engine, `docs/phase-2-ai-decision-engine.md`) → 3 (full real-time). Risk formulas never change.
- Upstox: backup close source at validation and the 9:20 AM entry check / Phase 1.5 alerts. Read-only keys in `.env`.

## Data facts learned (save re-discovery)

- F&O ban: `nsearchives…/archives/fo/sec_ban/fo_secban_DDMMYYYY.csv` from 2015 ("NIL" when none; weekends 404). ASM `api/reportASM` (longterm/shortterm) and GSM `api/reportGSM`: current lists only, no session needed.
- yfinance index backfill (2026-12-12, to 2024-06-30): NIFTY 50 filled 57/58 (2015-04-15 missing everywhere), VIX 60/60. Regime available from 2015-10-21.

- NSE's index archive (`ind_close_all`) has no files for 54 trading days in Mar–Jun 2015, plus NIFTY 50 missing 2016 (1) and 2023 (3), VIX missing 2016 (1), 2021 (2: 2021-02-12, 2021-03-30), 2023 (3). Regime starts Jan 2016.
- Price download complete 2015-01-01 → 2026-12: 3.03M rows, 0 failed days.

- Bhavcopy: old format `nsearchives…/content/historical/EQUITIES/YYYY/MON/cmDDMONYYYYbhav.csv.zip` to 2024-07-05; UDiFF `…/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip` from 2024-07-08. Old files date rows as `10-JUL-2020`, but some use `13-Jul-20`.
- NSE does **not** adjust prev close on ex-dates (UDiFF), so factors need an actions source.
- `ind_close_all_DDMMYYYY.csv` includes India VIX; old names "CNX …" are mapped to "NIFTY …".
- MTO delivery files: `archives.nseindia.com/archives/equities/mto/MTO_DDMMYYYY.DAT`.
- Public JSON that works without a session: corporate actions and board meetings (one call per year), FII/DII (latest day only). Bulk/block deal history API refuses plain requests (503); daily `bulk.csv` / `block.csv` work.
- yfinance: `.splits` gives ex-date + ratio; `.info` gives ROE (fraction), debtToEquity (percent), growth (fraction), sector, industry.

---

## Log

### 2026-12-18 — Profit in rupees and "why sold" on closed trades (All trades)

Closed rows now show the rupee profit under the Result chip and the sale reason in the last column ("Sell plan / why sold"). API adds `pnl` to `LiveTradeOut` (after costs, new `LiveTrade.pnl` in domain) and `example_pnl` to `PickStockOut` / `PlanTradeOut` (example shares on Rs 1 lakh, before costs, `domain/ai/illustration.example_pnl`). v2 and v3 already sent `pnl`. No money maths in the browser; no total-profit tile (that would need an API sum). v3 closed Result now shows R. 905 backend, 40 web tests green. Not committed.

### 2026-12-17 — Sticky table headers; live price on all open rows (All trades)
- Long tables (All trades and the shared table) scroll in their own box with a sticky header.
- New read-only `GET /live/prices?symbols=` (`entrypoints/screen_prices.py`), market hours only; All trades shows it on open rows outside the live lanes. **Display only:** no fills, no rule change; Result / Winning / Losing on those rows stay at the last close.
- Tests: 904 backend (`make check` green), 39 web. One real Upstox price fetched; not looked at in a browser. Uncommitted. Restart `make dev`.

### 2026-12-16 — All lanes: 2R target and 2-3 week hold (v3, AI picks); v2 lab results
- **User decision:** every lane gets a 2-3 week hold and a 2R profit target. Applied: AI full plan, AI swing, live AI swing (earlier today, ADR 0016); **v3 chance** now has goal fixed at 2R and a time stop of 10-15 trading days (`domain/chance/exits.py`, `MIN_GOAL_R = MAX_GOAL_R = 2`, `MIN_HOLD_DAYS, MAX_HOLD_DAYS = 10, 15`); the three v3 idea files were clamped to goal 2 / 15 days. v3 had already failed its gate, so this stays research.
- **AI picks:** new fixed exit rule `PICK_EXIT` in `domain/ai/picks.py`: stop 15% below the buy, target = buy + 2 x the stop distance (+30%), sell after 3 weeks. The AI sets none of it. Per-stock legs (`PickLeg`) with exit day and reason; sales at the next open after the trigger close. The v2 veto shadow still calls `scorecard()` without a rule (held to the next list), so it is unchanged. API `PickStockOut` has exit_day, exit_reason, held, stop_price, target_price, hold_until. Prompt now says "about three weeks".
- **v2 and the live v2 card: unchanged.** Lab results so far (research, OOS CAGR vs v2 17.6%): **+30% target 15.2% FAIL; +50% target 13.8% FAIL.** A target caps the winners momentum lives on. **15% stop + 30% target 8.8% FAIL (drawdown 21%); 20% stop + 40% target 11.2% FAIL (drawdown 24.5%).** All four fail the lab gate; the stops cut drawdown but cost far more return. Trials this quarter: 12/50. **2-3 week rebalance for v2 (research `rebalance_days` in the backtest and lab spec, off by default):** every 10 trading days OOS 14.3% (Sharpe 0.72, DD 33.9%) FAIL; **every 15 trading days OOS 19.8% (Sharpe 0.97, DD 36.9%) passes 6 of 7 checks and fails only the deflated Sharpe (0.863, needs 0.95)** = FAIL overall; every 15 days + 15% stop + 30% target 10.4% FAIL. 10 days loses and 15 days wins: a jump like that between neighbouring settings looks like noise, not an edge. Not used; v2 stays monthly. Trials this quarter: 15/50.
- Tests: 899 backend (`make check` green, 91.4% coverage), 36 web. Not looked at in a browser.
- **User must run:** `swing-edge backup`, `make db-upgrade` (migration `b3e6a1c80d47`), restart `make dev`. Still pending: `make schedule-install` (run at login).

### 2026-12-16 — ADR 0016: AI hold 2-3 weeks and a formula profit target
- **User decision:** AI full plan and AI swing hold 2 to 3 weeks (was 1-3 months); every trade gets a profit target; scope "AI lanes and v2"; target by formula 2R above the buy. CLAUDE.md section 5, ADR 0009 and ADR 0014 amended; new `docs/adr/0016-ai-hold-weeks-and-profit-target.md`.
- **AI lanes (live on paper):** `PlanLine.hold_weeks` 2-3; `target = fill + 2 x (fill - stop)` (`target_price()` in `domain/ai/plan.py`, `PROFIT_TARGET_R = 2`); the simulator sells at the next open after a close at or above it (`ExitReason.TARGET`); both lanes now end the hold by date (the plan lane used to sell at the next plan); live watcher sells at the live price when it reaches the target. API: `hold_weeks`, `hold_until`, `target_price`, `target_hits`. All trades has a Target column and the sell-plan text names target, stop and hold end.
- **DB:** migration `b3e6a1c80d47` renames `live_paper_fills.hold_months` to `hold_weeks` and adds `target_price`. **User must run `make db-upgrade` (back up first: `swing-edge backup`) and restart `make dev`**, or the live book errors. The one saved swing plan (months) is read with its hold capped at 3 weeks and a log warning.
- **v2: research only.** v2 has no stop, so 2R is undefined; added a research `target_pct` to the momentum backtest and the lab spec (not offered to the AI proposer). v2 is unchanged. Specs: `data/lab/ideas/v2_target30.json`, `v2_target50`, `v2_stop15_target30`, `v2_stop20_target40`. Results below once they finish. Earlier: v2 + 20% trailing stop failed the lab (OOS 13.2% vs 17.2%).
- 893 backend, 36 web tests green. Not committed.
### 2026-12-16 — Times in All trades
- Only the live lanes store a real time (`LiveFill.at`). API now sends `entry_at` (positions) and `entry_at`/`exit_at` (closed trades) for them; shown in IST. All other lanes fill at the next trading day's open by rule, so the table says "at the open (9:15)" (no clock time is stored; v3 sale time is "time not stored"). The price column has a grey caption: last close (with date), live (with last poll time) or the sale. 885 backend, 36 web tests green. Not committed.
### 2026-12-16 — Example shares for the AI lanes
- The simulated AI lanes keep no cash, so All trades now shows an EXAMPLE position: shares and total rupees if the money were Rs 1,00,000 (`domain/ai/illustration.py`, shares round down, hypothesis test). API: `example_shares`, `example_amount` on plan trades and pick stocks, `example_capital` on both scorecards. Marked "example on Rs 1,00,000" in the table. The scorecard returns do not use it. 885 backend, 35 web tests green. Restart `make dev` to see it. Not committed.
### 2026-12-16 — "How much" column; wider app
- All trades shows shares and rupees paid for paper accounts (v2, v3, live lanes) and the share of the money (weight) for simulated AI lanes. API: `cost` (shares x buy price, before costs) on v2 holdings and closed trades, v3 and live positions; v3 and live closed trades now also carry `quantity`, `entry_price`, `exit_price`, `cost` (so their buy and sell prices show too); `weight` on pick stocks. `LiveTrade` gained quantity and prices. App max width is 1600 px. 882 backend, 35 web tests green. Not committed.
### 2026-12-16 — Freshness note, Live badge, tab and filters in the URL
- All trades: a note says prices are the last daily close (date from the v2 book) and that Live rows refresh every 5 s (or why not: watch off, market closed); open rows of the two live lanes carry a Live badge. No socket: the dashboard polls (only the Live queries every 5 s; everything else is fresh for 60 s).
- URL state: `?tab=all` picks the tab (unknown value gives Today; back button works); the All trades filters are `strategy, type, status, result, stock`. Helpers in `shared/lib/urlState.ts`. 35 web tests green. Not committed.
### 2026-12-16 — Sell plan column; "Sold at / now"
- All trades has a "Sell plan" column for open trades: when (rule text, plus the hold end date for AI plan and swing) and price (always "No target price"; stop level where one exists). Column renamed "Sold at / now" because a held trade only shows the latest price. Backend: `hold_until()` in `plan_sim.py` (first day `hold_over` is true; test checks it matches), `PlanTrade.hold_months`, API `hold_months` and `hold_until` on plan trades. 882 backend, 30 web tests green. v2 and AI picks show a rule, not a date (month-end and next list dates are not in the API). Not committed.
### 2026-12-16 — All trades page made beginner friendly
- Added `shared/ui/InfoTip.tsx` (ⓘ tooltip: hover, focus, tap; Esc closes; fixed position so tables do not clip it). All trades page now has a "How to read this page" box, count tiles (shown, open, closed, winning, losing), tooltips on every filter and column, short strategy names with a Paper account / Simulated badge, friendly dates, ₹ prices, win/loss colour chips, "Still held" and "No stop". 29 web tests green. Not checked in a browser by me.
### 2026-12-16 — Prices on the AI scorecards and All trades
- Scorecards now carry prices: `PlanTrade.stop_price`, `PickPeriod.stock_prices` (domain); API `PlanTradeOut` has `entry_price`, `exit_price`, `stop_price`; `PickPeriodOut.stocks` has buy and sell price per stock. Display only; AI picks still have no stop (ADR 0008). Plan and picks tables and the All trades tab show buy, sell/now and stop. 881 backend, 26 web tests green. v3 closed trades and live closed trades have no prices in the API yet (shown as "–").
### 2026-12-16 — "All trades" tab
- New dashboard tab `All trades` (`frontend/src/features/all-trades/`): one list of every lane (v2, v3, live v2, live swing, AI picks, AI plan, AI swing) from the existing endpoints, no new API. Filters: strategy, type (paper account vs simulated AI scorecard), open/closed, win/loss, stock. Display only; the merge is in `allTrades.ts` with 3 tests. 26 web tests green. Not committed.

### 2026-12-16 — Buttons for AI picks and AI full plan
- Found: 15 Dec 18:30 daily job did not run (Mac off; no `daily.log`); installed plist still has `RunAtLoad` false (**user: re-run `make schedule-install`**). `ai_pick_lists` and `ai_plans` were empty, so `/ai/picks` and `/ai/plan` gave 404 (= empty state, not a bug).
- Built: `POST /ai/picks/make` and `POST /ai/plan/make` (header `X-Swing-Edge: ai-make`, router `routers/ai_make.py`), same use cases as the CLI `--make`. Buttons "Make AI picks now" and "Make AI plan now" on the AI picks page. Paper only, untested lanes, no orders. 881 backend, 23 web tests green. Not committed.

### 2026-12-15 — v3 paper lane built (S7/S8) and a lane tag decision
- User asked to run all plans in parallel on paper. v3 still FAILED Gate v3, so it is labelled research: suggestions only, no real money (dashboard banner, CLI line).
- **Design:** the v3 paper account is the same `run_chance` simulator replayed day by day from the account start on real data (no new rules, no live state). `ChanceResult` now returns cash, open holdings and tomorrow's orders; `ChanceData.off_days` blocks new buys when the Start/Stop switch is off (exits always run). ASM/GSM stocks are never bought.
- Built: tables `chance_paper_account`, `chance_paper_switch` (migration `e4d1b7a93c20`), `ChancePaperRepository`, use case `chance_paper`, CLI `swing-edge chance paper-init | paper | switch on|off`, API `GET /v3/book`, `POST /v3/switch` (header `X-Swing-Edge: v3-switch`), dashboard tab "v3 chance", fifth lane row.
- **2026-12-15 (night): the AI swing prompt now includes each stock's live move today vs the last close** (ADR 0014 amendment). Market hours + token only; a dead source falls back to the old prompt. Other AI lanes unchanged (their prompts have no live field). 880 backend tests green.
- **2026-12-15 (night): Live paper watch built (ADR 0015, C8).** While `make dev` runs and `SWING_UPSTOX_ANALYTICS_TOKEN` is set, a background thread polls live prices (every 10 s, 09:15-15:30 IST weekdays) and paper-fills the waiting v2 card and the latest AI swing plan at the live price (gap limit 5%, stops/holds/cooldown/max 5 for the swing lane). Separate ledgers of Rs 1 lakh each in `live_paper_fills` (migration `a9c3d5e7f102`). Holiday guard: all watched prices equal to the last close = market looks closed. Live tab shows status, held stocks and finished trades. Official next-open lanes untouched, so the two can be compared. The Upstox token is set in `.env` and a read-only check returned real live prices (RELIANCE, INFY, TCS); the watcher starts with `make dev` and says "nothing to watch" until a card or AI swing plan waits. No live paper fill has happened yet. 879 backend, 23 web tests green. Not committed.
- **2026-12-15 (night): AI swing lane built (ADR 0014, C7).** "Ask AI now" button on the AI picks page asks the AI on the latest loaded day (momentum top 40, limits as ADR 0009 C) and paper-trades it: fill at the next open, hold ends on its day, max 5 open, 30-day re-buy cooldown. Table `ai_swing_plans` (migration `f7b2c91d4a05`, applied to the real DB), API `GET /ai/swing`, `/ai/swing/scorecard`, `POST /ai/swing/ask`; sixth lane row. Button only (no daily-job step). Gemini then Ollama are configured. Press **Run check now** first so prices are fresh. 863 backend tests, 21 web tests green. Not committed.
- **2026-12-15 (late):** `ai_veto` is now a daily-job step after `ai_plan` (`veto_step` in `entrypoints/jobs/daily.py`); it runs only on a day with a new card. Veto text moved to `domain/ai/veto.veto_list_text`. 856 tests green. First manual `daily` ran green (data to 14 Dec, ASM/GSM loaded, `data/logs/daily_manual.log`). v2 paper account Rs 1,00,000 and v3 paper account Rs 1,00,000 both open; no card yet. The 18:30 launchd run had never fired before; check `data/logs/daily.log` after tonight.
- **Lane tag decision:** instead of adding a `lane` column and changing primary keys on the live v2 paper tables (risk without benefit), lanes are separated by their own tables and a lane name (`v2_momentum`, `v3_chance`, `ai_picks`, `ai_plan`, `v2_veto`) in the API and dashboard. v2 tables are untouched.
- **Finding:** at Rs 1 lakh v3 takes no trades (237 plans round to zero shares, 114 fail the cost rule); at Rs 10 lakh a 70-day replay took 5 trades. **Waits on the user:** v3 paper capital, then `swing-edge db upgrade` and `chance paper-init --capital N`.

### 2026-12-15 — ADR 0013 approved; veto lane (C2) finished
- User approved ADR 0013. CLAUDE.md §5 now has the veto exception (remove only, max 5).
- Built: `infrastructure/ai/vetoer.py` (strict JSON, whole answer rejected on a rule break), `ai_vetoes` table + migration `c2a8e1f07b3d`, `SqlVetoRepository`, use case `ai_vetoes` (`make_vetoes`, `veto_scorecard`; cards the AI did not answer for count in neither lane), CLI `swing-edge ai veto [--make|--score]`, fourth lane row "v2 minus AI vetoes".
- Bug fixed in C1: the AI picks lane skipped its first period (curve began after it); `curve_with_start` + test.
- **Waits on the user:** `swing-edge db upgrade` on the real DB (new table), then `ai veto --make` after each card. Not wired into the daily job yet.

### 2026-12-15 — C3, C4, C5 done; C2 core done (needs approval); C6 blocked
- **C3** risk panel: `domain/risk/portfolio_risk.py` (beta, VaR, CVaR, volatility, correlation pairs; 100% covered), use case `portfolio_risk`, `GET /paper/risk`, panel on the Portfolio page (paper book only).
- **C4** peers: `domain/market/peers.py` (sector median on ROE, growth, debt, pledge; needs 3 peers), port method `sector_snapshots`, `GET /ai/peers`, Today page panel. Contradictions line is plain rule text.
- **C5** lab: new blocks `adx_14`, `obv_trend_60` (panels built in `lab_inputs_from` when bars hold high, low, volume). Not used by any spec yet; first trial must pass the lab gate.
- **C2** veto lane: ADR 0013 **Proposed**; pure core built (`domain/ai/veto.py`). No LLM adapter, table or CLI until the user approves the ADR. CLAUDE.md §5 not changed yet.
- **C6** blocked: no free cash flow, shares or market cap in our DB.
- `make check` green (820 tests, 90.9% coverage), `make web-check` green (20 tests), arch kept.

### 2026-12-15 — New phase: lane compare + ideas from india-stock-ai (plan: `docs/phase-compare-and-steal.md`)
- Reviewed the public repo `india-stock-ai` (no data in it; live yfinance only). Kept ideas as info-only steps C2–C6; not copied: LLM BUY/SELL and targets (rule 5), yfinance data, Markowitz weights.
- **C1 built:** pure `domain/ai/lanes.py` (`summarize_lane`, 90-day "too early" mark); use case `lane_compare` (v2 paper + AI picks + AI plan); API `GET /lanes/compare`; "Lanes side by side" panel on the AI picks page. 5 + 2 + 1 new tests; `make check` green (792), `make web-check` green.
- Next: C2 veto lane needs an ADR 0009 amendment and the user's approval first; C3 (portfolio risk panel) needs no ADR.
- The other chat's work (v3, run-check, etc.) is still uncommitted in the working tree; nothing of it was touched.

### 2026-12-15 — Paper gate set to the user's numbers; two more tests
- **Paper pass criteria now in code** (`domain/portfolio/gate_c.py`, `swing-edge paper report`): return within 2 points of the shadow backtest on the same dates; real slippage <= 15 bps; >= 95% of card lines followed by a real fill (same stock, side, exact quantity; missed or extra trades count as failures; needs real fills logged); drawdown < 20%. Months >= 2 stays. Paper fills at the open, so slippage can only be measured from real fills in the journal.
- **20% drawdown alert** (level 3, urgent): "stop and review before any new buy". The 15% alert stays.
- **Swing pullback with a buy-above-high trigger** (from the pasted text), 2016-2026: 1,135 trades, win 36.5%, -0.12R, PF 0.78; walk-forward OOS -0.14R. FAIL, worse than the open fill. Code kept as `--entry buy_stop` (research only).
- **v1 + VIX jump guard only** (continuous, 2019-2026-12-11, dividends in): 27.0% / Sharpe 0.97 / worst fall 21.0% (v1: 27.4% / 0.94 / 30.7%). Passes all 5 go/no-go checks vs v1. Caveat: the guard was seen on this data before. v2.1 full set is worse. **Not live: waits on the user's approval to add the guard.**
- Tests: 785 backend pass, 20 frontend pass. Nothing committed.
- User still has to re-run `make schedule-install` (run at login) and restart `make dev`.


### 2026-12-15 — v1 vs v2.1 study (plan fixed first: `docs/v2.1-test-plan.md`)
- `swing-edge v21` runs it: steps one at a time, 0.10% and 0.15% slippage, dividends (NSE ex-date amounts, 11k payments), Sharpe over 6.5%, benchmarks Nifty 500 / Momentum 30 (TRI = price + NSE div yield) / equal-weight top 200 (substitute), without 2021+2023, 76-cell grid. Go/no-go = GO, but only step 4 (VIX guard) helps; steps 1 and 3 hurt. v1 continuous = 27.4%, not the 17% quoted before (that restarted from cash each January).
- Paper pass criteria written in the plan (95% rule-following, 0.15% slippage, within 2 points of a shadow simulation, stop at 20% drawdown). Code for the new paper gate not changed yet; waits for the user.

### 2026-12-15 — v3 engine bugs fixed; corrected numbers (the earlier v3 numbers below are invalid)
- Bugs: the 15% drawdown pause blocked buying forever in the v3 backtest; a stock with no more bars was held forever. Fixed with tests (pause off in backtests as the old engine; sell at last close after 10 missing days).
- Corrected walk-forward OOS vs v2 17.4%: baseline 0.9%, ride winners 3.0%, big breakout 1.3%, dips 0.6%. All still FAIL. S5 buy time (2022+, in sample): -3% to +3.8% CAGR across rules; no rule makes v3 competitive. The old trial-log rows are from the buggy engine.

### 2026-12-15 — v3 fails Gate v3 (four rule sets); S4 and "Run check now" built
- Walk-forward OOS vs v2 17.4%: baseline 2.7%, ride winners 0.2%, big breakout 2.6%, dips only 1.5%. All FAIL (specs in `data/lab/chance/ideas/`; 8/50 trials this quarter). At most ~50% of money is invested under the v3 limits (5 buys of ~10%).
- S4 minute loader and S5 code (`swing-edge chance buy-time`) built; the S5 real run was still going when this was written.
- S8 parts (ADR 0012): `POST /run-check` + dashboard button, job lock, "late" card flag, daily job at login (**user: re-run `make schedule-install`**). No v3 live parts (gate failed). `make check` 763, `make web-check` 20. Uncommitted on `phase-v3-swing`.

### 2026-12-15 — v3 plan proposed; Upstox minute bars checked
- User wants trades on a chance (any day, goal/stop exit), v2 kept as fallback. Wrote `docs/phase-v3-chance-swing.md` + ADR 0011 (Proposed), then accepted by the user the same day: separate paper money, risk limits kept, v3 stops 8–15%.
- S1 done: `domain/chance/triggers.py` (leaders top 40, breakout on volume, pullback turn) and `exits.py` (stop 8–15%, goal R, time stop; reuses `risk/exits.exit_fill`). No-look-ahead property test.
- S2 done: `plan_chance` (spec 1% risk, 5% open risk, 5 positions, 2 per sector, cost filter; stop % from the signal close, levels re-set at the fill) and the any-day backtester (hand-worked fixtures). **Finding:** at Rs 1 lakh, 1% risk with a 10% stop gives ~Rs 10,000 buys; fixed fees (DP Rs 16 per sell, STT both sides) exceed the spec's 0.3%-of-value cost filter, so every v3 buy is rejected. Works at Rs 10 lakh.
- User asked for a "Run check now" dashboard button (paper trades by itself, real trades as suggestions only) + run at login: step S8.
- Upstox V3 `historical-candle/{key}/minutes/1/{to}/{from}`: 1-minute bars from **2022-01-03** (375 a day); Dec 2021 and older empty. Read-only check with the Analytics token.

### 2026-12-14 — Lab proposer sees earlier rules (never results)
- Planned "AI gets lab results" clashed with ADR 0007 (the AI must never see test results). User chose **rules only, no scores** (ADR 0007 amendment). `lab propose` prompt lists each earlier trial's rules (`rules_line`), baseline included; `repeat_of` flags a proposal with an earlier trial's exact rules. Loader `tried_specs` reads `data/lab/specs` + `data/lab/ideas`.
- Also 2026-12-14: schedule installed (daily 18:30, morning 08:45, entry check 09:20; verified with launchctl). PR #16 merged.

### 2026-12-14 — Modern dashboard: budget bar + Paper/Real switch
- One trade book for both: `paper_book` (paper fills) and `real_book` (journal fills, costs estimated with `CostModel`); `/paper/book` and `/real/book` share `TradeBookOut` (budget, invested, used %, cash, total P&L). Real budget = new setting `SWING_REAL_BUDGET` (unset: no budget bar). A real history that sells what was never logged returns 409 with the reason.
- Dashboard (dataviz skill): hero total value, budget meter (same-ramp track), KPI row, holdings as rows (buy → now, weight meter, P&L chip), Trades as cards (best/worst, closed trades), fill log; table views kept. Buy/Sell tags neutral (status colours only for Win/Loss). Paper/Real switch remembered in the browser. Checked by headless screenshots in light and dark with sample data.

### 2026-12-14 — Paper trade history + dashboard pages
- Gap found: paper sells kept no price or P&L (only cash changed). New `paper_fills` table (migration, applied to the real DB) saved in the same transaction as the position change; `paper init` reset clears it.
- Domain `paper_trades.py`: FIFO round trips (costs split by shares), open-lot P&L, summary (win rate, best/worst), `fill_gap`. Use case `paper_book`; API `/paper/book`; `/paper/card` lines now carry `fill_price` + `slippage_pct`.
- Dashboard: Portfolio page (buy date, buy price, last price, P&L ₹/%, weight, days; "How paper trading works"; plain-words lines) and new Trades tab (summary, best/worst, latest trades in plain words, all closed trades, every buy and sell). Today card shows the fill price next to the card price.

### 2026-12-14 — Missed month-end catch-up
- Risk found: if the Mac was off at 18:30 on a month-end, the next run saw a non-month-end day and **no card was made**; a month ending on an exchange holiday was also missed (calendar rule only). Also a missed fill day filled at a later open than the backtest.
- Fix: `month_ends_due` / `due_card_day` (domain) find month-ends from the data (next trading day in another month) plus the calendar rule for today; `rebalance_due` makes a missed card from that day's data and fills it at once; `fill_card` always fills at the first trading day after the card (T+1 open). Daily order now fill → rebalance → mark. Telegram says "Catch-up: …". Several missed months: only the latest, with a warning.

### 2026-12-14 — Paper trading started (Rs 1 lakh) + Gate C capital fix
- User chose Rs 1 lakh. Backtest 2016-2026 (in-sample): Rs 10L CAGR 22.0%, Sharpe 1.03, DD 44.1% vs Rs 1L 20.4%, 0.98, 44.8% (share rounding: 35 of 677 universe stocks cost > Rs 5,000 = 1/20 of capital).
- Bug fixed: `paper report` (Gate C) always backtested at Rs 10L; now `gate_c_backtest_config` uses the paper account's capital.
- Bug fixed: tests read the real `.env` (a CLI test sent a real Telegram message once Telegram keys were set). `tests/conftest.py` now ignores `.env` for every test.
- Telegram test message sent OK. Backup `swing_edge_20261214.db.gz` (601 MB) before `db upgrade` + `paper init --capital 100000`.

### 2026-12-14 — Upstox U4: first real call
- Analytics Token in `.env`. LTP V3 data keys are `NSE_EQ:<TICKER>`, `instrument_token` is `NSE_EQ|<ISIN>` (as parsed). Historical close for 2026-12-11 equals NSE (INFY 1204.0, TCS 2646.6); intraday `days/1` gives today's bar. Real replies saved as fixtures.

### 2026-12-14 — Gemini model pinned
- Real Gemini key now in `.env` (was the `changeme` placeholder). First real call failed: `gemini-flash-latest` exists only on API v1beta and the SDK calls v1, so every check had fallen back to Ollama. Default pinned to `gemini-3.8-flash` (fixed model keeps verdicts comparable). Verified with a direct call. Old INFY verdict (ollama) stays cached; new news gets Gemini.

### 2026-12-14 — Upstox read-only checks (ADR 0010)
- `phase-lab` merged to `main` (PR #11). User chose: Upstox checks before paper trading; Analytics Token (1 year, GET only, no daily login); warn at a 5% gap up, warn only.
- Built: `LivePriceSource` port, `infrastructure/market_data/upstox.py` (LTP V3, historical + intraday V3 candles, `NSE_EQ|ISIN` keys), `entrypoints/upstox_wiring.py`, `entry-check` command + launchd 09:20, Upstox as validation backup. Empty backup result now warns (was a silent pass). Parsers follow the docs' examples; U4 = confirm with a real call.
- User plan: Upstox for data/checks; Zerodha for real trades later (orders by hand; Kite API only read-only, e.g. fills into the journal; check static-IP rule first; tradebook CSV is the simpler path).
- Trades taken in the broker are not read automatically: account APIs need a static IP. Log fills with `journal add`; tradebook CSV import still waits for a broker sample.

### 2026-12-14 — News freshness + routine-filing filter
- `ai news` / `ai check` refetch today's NSE filings when the saved copy is older than 15 minutes (`refresh_after`); the evening job stays once a day. Found while answering the user: before, a second run the same day showed the morning copy.
- Routine filings (investor meets, newspaper copies, shareholder meetings, trading window, depository certificates, ESOP, record dates, monitoring-agency reports; ~40% of filings) are left out of AI prompts, card filing counts and mood ("Trading Window" notices averaged −0.40 mood). Lab NEWS_MOOD_30D block unchanged (keeps lab results comparable). Vector DB discussed: not needed now (prompts ~2–3k tokens, exact SQL retrieval); revisit for full filing PDFs (sqlite-vec).

### 2026-12-14 — L9 trials: first lab CANDIDATE (rising-VIX guard)
- Pump filter: OOS 13.4%, Sharpe 0.76, DD 32.3% → FAIL (drops real winners too). Breadth guard: 14.6%, 0.80, 39.4% → FAIL. **Rising-VIX guard (no new buys while VIX +20% in 10 days): 18.5%, 1.05, DD 22.0% → all 7 checks pass, CANDIDATE**; helped in 2020 (+19.9 vs +12.3) and 2022 (+3.8 vs −5.1), lost in 2026 (0.0 vs +11.6). Thresholds were fixed before testing. Trials 4/50 this quarter. Lab phase complete.

### 2026-12-14 — ASM/GSM risk rule + docs housekeeping
- User approved: no new buys of stocks on NSE's ASM/GSM lists that day, for the monthly card (note "Skipped (NSE ASM/GSM surveillance)"), AI picks and AI plan (pool excludes them); held stocks kept (urgent alert already exists); unknown list → nothing skipped + warning. Live only (no list history), backtests unchanged. Rule added to CLAUDE.md §5.
- BUILD_STEPS: stale early steps (1.3, 3.1–3.3, 4.1, week-1 checklist) ticked with notes; only L9 open (trial results pending).

### 2026-12-14 — L9 guards + compressed backups
- L9: `no_pump` filter (one-day jump > 10% + volume > 3x 20-day average + delivery < 30%, flags last 20 days; no delivery data = not flagged) and `market_guard` breadth (< 50% above 200-day average) / vix_rising (VIX +20% in 10 days) as extra no-new-buys days. Commit `8c8c161`. Three real trials running.
- Backups now gzip-compressed: real copy 601 MB vs ~1.75 GB database; `swing-edge restore FILE NEW.db`. 7 copies ≈ 4.2 GB instead of ~12 GB. L8 commit `0f72a00`.

### 2026-12-14 — Lab L7: the AI proposes specs
- `lab propose "idea"`: Gemini then Ollama fill the spec form (catalogue names only, limits enforced, never sees results); spec saved with `proposed_by`; `lab run` counts it as an LLM trial. Commit before: `11e3ba6` (T5).

### 2026-12-14 — T5: AI full plan wired in
- `ai_plans` table + migration (applied to the real DB), repository, planners, `ai_plan` month-end step, `ai plan --make/--score`, API, dashboard section with plan lines, cash, scorecard and stop-outs. Commit before: `8560d7d` (T4).

### 2026-12-14 — T4: AI plan simulator + scorecard
- Pure simulator with stops (gap fills at the open), 1–3 month holds, weights and costs; `make_plan` and `plan_scorecard` use cases. L9 ideas spelled out (pump filter = big one-day jump + volume burst + low delivery; market-fall early warning = falling breadth / rising VIX added to the weak-market rule). Commit before: `a74500e` (T3).

### 2026-12-14 — Lab trial 1: v2 + 20% trailing stop = FAIL
- OOS 2019–2026: CAGR 13.2% vs v2 17.2%, Sharpe 0.78 vs 0.91, max DD 24.8% vs 34.5%, profitable 5/8. 2020: −1.0% vs +12.3% (stopped out in the COVID crash, missed the rebound). Fails excess, Sharpe, years, beats-v2, stability. Trials used 1/50 this quarter. User asked about fake-bullish moves and market-fall prediction: guards exist (liquidity, ASM/GSM/ban alerts, regime rule, 6-1 skip, AI one-off-spike flag); proposed lab tests: low-delivery pump filter, breadth/VIX-trend regime, ASM/GSM exclusion (live only).

### 2026-12-14 — T3: AI full plan model + limits (ADR 0009 C)
- Plan lines: entry next_open | skip; weight 5–30% (total ≤ 100%), stop 10–25% below the buy price, hold 1–3 months; stop price by formula from the fill. Strict parser rejects the whole answer on any break. Commit before: `45f3395` (T2).

### 2026-12-14 — T2: lab exit and size rules (ADR 0009 B)
- Trailing stop (sell at the next open after a close X% below the high since buying; gaps fill at the open), hold 1–3 months (rebalance every N month-ends), inverse-volatility sizing for new buys. Spec fields with limits; defaults reproduce v2 exactly. 614 tests. Commit before: `05a3474` (T1). First counted lab trial started: v2 + 20% trailing stop.

### 2026-12-13 — T1: AI advice notes (ADR 0009 A)
- Picks may carry advice (timing now/wait + why, size normal/smaller + why, stop idea in words, hold idea); strict parsing (e.g. "buy at 432" as timing is rejected); stored; shown on the card, CLI and dashboard; the scorecard reports average and worst return per advice value. Commit before: `88454f9` (L6).

### 2026-12-13 — Lab L6: commands + real baseline
- `swing-edge lab example|run|baseline|trials`. Real baseline (v2 as a spec) reproduces plain momentum year by year: OOS 2019–2026 CAGR 17.2%, Sharpe 0.91, max DD 34.5%, DSR 0.996; all v2 Gate B checks pass. 606 tests.

### 2026-12-13 — Lab L5: trial log + budget
- CSV trial log, 50 counted trials per calendar quarter (`TrialBudgetError` on the 51st); re-runs of the same spec hash and the baseline are free. Commits: `c4a981b` (L4), `a5a7f4c` (ADR 0009).

### 2026-12-13 — ADR 0009: AI advice (A), lab exit/size rules (B), AI full plan (C)
- User chose all three. C limits (user): size 5–30% (total ≤ 100%), stop 10–25% below entry, hold 1–3 months (month-end exits), entry = next open or skip; limit-price entries wait for the live price API the user will add later. CLAUDE.md §5 has a scoped exception for the separate "AI full plan" list. Steps T1–T5 in BUILD_STEPS. Lab L4 done but not committed yet.

### 2026-12-13 — User decision: paper trading last
- The user will start paper trading (`paper init`, `make schedule-install`) only after all planned features are complete. Do not prompt for it before then. Consequence noted to the user: Gate C (2–3 months of paper results) and any real money start only after that.

### 2026-12-13 — Lab L4: gate + walk-forward
- Deflated Sharpe (Bailey & López de Prado) with a worked example; `lab_gate`; spec ±20% variants; `lab_walk_forward` on the v2 windows with v2 baseline; `lab_checks` gate table. v2-as-spec alone reproduces the v2 baseline exactly. 594 tests. Commits before this: `61ba602` (L3), `adc4368` (ADR 0008 AI picks).

### 2026-12-13 — ADR 0008: AI pick list (branch `phase-lab`, uncommitted with lab L3)
- User wants the AI to pick trades and will check each by hand. ADR 0008 (Accepted): AI chooses 5 stocks from the momentum top 40; sizing (equal weight), entry (next open) and holding (to the next list) are fixed; separate "untested" list; tracked on paper vs Nifty 200.
- Built: `domain/ai/picks.py` (facts, prompt, pick model, scorecard, text), `LlmTradePicker` (strict: only pool stocks, no duplicates, ≤ 5), analysts gained a shared `ask`, `ai_pick_lists` table (migration `134f01c19703`, applied), `ai_picks` use case, `ai_picks` step on card days, `ai picks [--make|--score]`, `/ai/picks` + `/ai/picks/scorecard`, dashboard "AI picks" page; every page now has a one-line description. 585 backend + 10 web tests.
- FinBERT history done: 982,712 filings (878,981 neutral, 78,250 negative, 25,481 positive). NEWS_MOOD_30D coverage is now 100%.

### 2026-12-13 — Lab L3: backtest hook
- `MomentumConfig.scores` (rank by a spec's panel; everything else unchanged) and `application/backtest/lab_data.py`. Proof: momentum v2 as a spec gives an identical equity curve, costs and exits on a 30-stock, 4-year fixture.

### 2026-12-13 — AI strategy lab L0–L2
- Branch `phase-lab` from main (PRs #8 phase-2-ai and #9 chore-cleanup merged). L0 answers (ADR 0007): no sector groups in v1; limits MAX_BUFFER_RANK 40, MAX_BLOCKS 4, MIN_DSR 0.95, MIN_GROUP_SIZE 50; news block only after 95% FinBERT coverage; baseline = momentum v2.
- L1 `domain/lab/spec.py`: Block / Filter / GroupBy catalogue, `StrategySpec` validation, dict round trip, `spec_hash`, `momentum_v2_spec`. L2 `domain/lab/score.py`: z-scored weighted blocks, vol-bucket and regime groups, filters. MOM_6_1-only spec ranks exactly like v2; no look-ahead. 564 tests. Ollama stopped at the user's request.

### 2026-12-13 — ADR 0007: AI strategy lab (Accepted)
- Read the open-source Vibe-Trading repo (LLM writes strategy code, weak overfitting checks, live orders behind a mandate gate). User liked "AI gives a strategy".
- Drafted `docs/adr/0007-ai-strategy-lab.md`: research only, LLM fills a typed `StrategySpec` (no code runs), same backtester, every trial logged with a deflated-Sharpe bar, paper trading as the real holdout. **User approved same day:** 50 trials per quarter, monthly rebalance only, screen on v2 walk-forward years 2019–2026; per-group rules (sector, volatility, regime) allowed, per-stock rules not. Nothing built yet.
- Lab build plan written: `docs/phase-ai-strategy-lab.md` (steps L0–L8, also in BUILD_STEPS; listed in CLAUDE.md read-first). Found: no point-in-time sector history, so sector groups are an open point.
- Also compared TradingAgents (TauricResearch): research reports only, no backtest, no trading. Advised: use alone as an optional research tool, not inside swing-edge. Paper trading for v2 still comes first.

### 2026-12-13 — Cleanup + on-demand news tools (branch `chore-cleanup`)
- Migration `682e52dd0b76`: names the unnamed `signals` unique constraint on older DBs (no-op on fresh ones); real DB now drift-free.
- Gap review with filings evidence: 17 unclear gaps touch universe stocks. User approved: manual `demerger` QUESS 2025-04-30, STAR 2024-12-20, HERCULES 2024-10-25 and `special_dividend` ASTERDM 2024-04-23 (new action kinds); `data/manual/confirmed_gaps.csv` = IIFL, PAYTM (RBI actions), WENDT kept as real moves. Re-adjusted: 1,547 actions, 646 gaps left to review. Unadjusted gaps can only make results look worse.
- FinBERT now scores newest first (restarted). New `ai news SYMBOL` (fetch + score + 30-day list, ~11 s) and `ai check SYMBOL` (live facts incl. after-close filings, ~36 s with Ollama). `/ai/card` shows only the card's own checks. Test DB copy deleted. 540 tests.
- Decisions explained to the user: keep 2016+ news (needed to walk-forward-test mood); plain SQLite, not a vector DB (exact symbol + date lookups, point-in-time).

### 2026-12-13 — Phase 2 step 8: AI in the API and dashboard
- `/ai/card` (reasons per line + shadow-mode verdicts, reasons cached per card day), `/ai/news/status` (filings, scored, latest). `NewsRepository.counts()`.
- Today page: "Why this card · AI news check" panel. Ollama `qwen3:8b` (5.2 GB) installed. 9 web tests, backend tests green locally and in a CI-like env.

### 2026-12-13 — Phase 2 step 7: card explainer; CI fix
- CI failed: mypy could not find the optional `ai` libraries. Fixed with mypy overrides (torch, transformers, lightgbm) and `importlib` for google.genai; verified in a clean env without the `ai` group.
- `domain/ai/explainer.py` (template reasons from computed facts), `explain_card.py` use case, `card_reasons` step right after `rebalance`, reasons printed by `paper card`. Real test on a DB copy: 20 buys explained (rank of 624, returns, 52-week high, volatility, filings, events). 536 tests.

### 2026-12-13 — Phase 2 step 6: news check (shadow mode)
- `domain/ai/news_check.py` (verdict confirm/caution/risk_flag, red flags, prompt from public facts only, prompt hash). Adapters `GeminiAnalyst` (google-genai, JSON mode) and `OllamaAnalyst` (`/api/chat`, schema-constrained, `think: false`), 3 tries with backoff, Pydantic-validated (strict enums, long text cut).
- `news_checks` table (migration `b5f4cf43f86a`), cache by prompt hash; `run_news_checks` (point-in-time facts: filings + FinBERT, events known by the card day, momentum rank); `news_check` step after `sentiment` on card days; `ai check-card`. Settings: `SWING_LLM_ORDER`, `SWING_GEMINI_MODEL`, `SWING_OLLAMA_MODEL` (old unused `SWING_LLM_PROVIDER` removed). NewsItem now carries its sentiment. Ollama `qwen3:8b` pulled. 532 tests.

### 2026-12-13 — Gate AI-1 FAILED
- OOS 2019–2026: re-ranked CAGR 17.2% = momentum 17.2%; Sharpe 0.99 vs 0.91; max DD 19.7% vs 34.5%; better in 4/8 years (worse in 2024–2026); ±20% variants −1.7% … +1.9% excess. Fails excess ≥ +2%, 5/8 years, stability. Re-ranker not used; nothing tuned to pass. Possible retest with FinBERT features (counts toward the guard, user decides).

### 2026-12-13 — Phase 2 step 5: LightGBM re-ranker + Gate AI-1 (code)
- `domain/ai/ranker.py`: `RankerParams` (depth 3, lr 0.05, 200 trees, strong regularisation), ±20% variants, purge (last 2 month-ends before a test year), monthly-percentile target, `gate_ai1`.
- `MomentumConfig.rerank`: per month-end order that outranks momentum (only stocks momentum can rank). `rerank_validation.py`: train 3y purged → predict test year → plain vs re-ranked on the same days, chained. `ai rerank-gate` command; every variant run appended to `data/review/ai_variants.csv` (overfitting guard).
- `lightgbm` 4.x in the `ai` group via its native API (no scikit-learn); needs Homebrew `libomp` (installed). **Rule: torch (FinBERT) and LightGBM must not load in the same process on macOS** (two OpenMP runtimes abort); `make check-ai` runs them separately. 515 tests.

### 2026-12-13 — Phase 2 step 4: dataset builder
- `domain/ai/dataset.py`: month-end momentum top 40; 14 point-in-time features (momentum 6-1/12-1/3m, rank change, DMA 50/200 distance, 52-week-high distance, 60-day vol, 6-month max drawdown, 126-day beta, log turnover, regime, VIX, breadth); label = open after T to open after next month-end (the card's fills), minus the month's median. Delisted = last close. Tests prove no future data in features.
- `ai dataset` command → `data/ai/momentum_dataset.csv.gz`. Real: 5,240 rows, 131 month-ends, 44 s. Fix on the way: pandas `rolling().cov(Series)` misaligned; beta now computed directly.
- FinBERT runs via Hugging Face `transformers`, not Ollama (user asked); model cached in `~/.cache/huggingface`.

### 2026-12-13 — Phase 2 step 3: FinBERT sentiment
- `torch` 2.15 + `transformers` 5.27 in the optional `ai` group (`make setup-ai`); M4 GPU (MPS) works, about 400 filings/s.
- `Sentiment` (label + score = p(pos) − p(neg)), `SentimentScorer` port, `FinbertScorer` (lazy imports), `score_news` (chunks, resumable), `ai sentiment` command, `sentiment` step after `news` in `daily` ("not run" without the `ai` group).
- Real check: order win 0.88 positive, CFO resignation 0.77 negative, newspaper notice 0.94 neutral. `ai`-marked tests run only with `make check-ai`. 495 tests.
- User has Ollama installed: an option as a local fallback for the Gemini check (step 6).

### 2026-12-13 — Phase 2 step 2: news collector
- User approved the AI plan (all 4 points). ADR 0006. Google News RSS dropped (feed terms allow only a personal reader).
- NSE corporate announcements: no cookies, 7-day windows complete (~2,000 filings), history back to 2016 with exact times. Filing after 15:30 IST = known next day.
- New: `NewsItem`, `NseAnnouncementSource` (gzip cache; settled windows cached forever), `news` table (drop+create migration `f232c54509ab`: old placeholder was empty and had an unnamed constraint), `SqlNewsRepository`, `collect_news`, `data news --start`, `news` step last in `daily`. Only universe stocks + holdings stored. 490 tests.

### 2026-12-13 — Phase 2 AI plan rewritten for momentum
- Branch `phase-2-ai`. Models: LightGBM + FinBERT local, Gemini free tier in the cloud (user decision), no-LLM fallback. Gate AI-1 (re-ranker vs plain momentum), Gate AI-2 (news flags, shadow mode first). 4 open points for the user. Also: `make dev` (API + dashboard together). No code until approved.

### 2026-12-13 — Phase 1.5 alerts built
- All 6 build-order steps done: rules, storage, evening step, morning command + launchd, `/alerts` + dashboard panel, simulated-month test (no duplicates; a two-week ban re-alerts only after 5 weekdays). Uncommitted: the commit was held for the user's go-ahead.

### 2026-12-13 — PR #4 merged to main; Phase 1.5 plan rewritten
- User merged `phase-0-setup` into `main`. New branch `phase-1-5-alerts`: alerts plan rewritten for monthly momentum (9 alerts, end-of-day data, no live feed in v1).

### 2026-12-13 — Phase 5 dashboard + first real daily run
- Delivery download done (MTO "rade Date" typo fixed); migrations applied; first real `daily`: all steps OK, fundamentals 667 saved.
- React dashboard (Today, Portfolio, Performance chart, Journal, Health), generated API types, `/index/{name}` endpoint, 9 frontend tests, CI web job, CLAUDE.md frontend rules.

### 2026-12-13 — FastAPI (4.4)
- User confirmed Gate C v2 criteria. Read-only local API (`swing-edge api`), schemas with money as strings, tests incl. `/docs`.

### 2026-12-12 — Journal + Gate C report
- `paper_equity` + `fills` tables, `paper_mark` daily step, `journal add|list`, `paper report` with Gate C v2 checks (assumption to confirm).

### 2026-12-12 — Gate B v2 approved; rebalance cards + paper trading
- User approved Gate B v2. Rebalance card domain (shared sizing with the backtest), paper account/positions/cards tables, `make_card` / `fill_card` / `paper_status`, daily steps `paper_fill` + `rebalance`, CLI `paper init|status|card`.

### 2026-12-12 — Drawdown study, relative gate, Telegram, backup
- Brake rejected (CAGR 22% → 6.8%); Nifty itself scores ~40% on the MC drawdown test → user made the check relative (`1a55819`).
- Telegram summary + weekly fundamentals (`c09c20d`); backup + launchd template.

### 2026-12-12 — Momentum v2 results + flow collectors
- Momentum backtest (`2e23697`): in-sample CAGR 22% / Sharpe 1.03; walk-forward OOS CAGR 16.6% / Sharpe 0.89 / DD 29.5%; MC DD 33.9% fails. Stability holds.
- FII/DII + bulk/block collectors and `deals` table (`51e6ea9`).

### 2026-12-12 — Strategy proposal v2 + Step 4.1 data chain
- `docs/strategy-proposal-v2.md`: monthly momentum ranking with portfolio Gate B (waiting for user).
- `application/jobs.py` (run_chain, stop on failure/block), `SqlJobLog`, `entrypoints/jobs/daily.py`, CLI `daily` and `jobs`.

### 2026-12-12 — RS leader built and tested: Gate B failed (all 3 setups fail)
- RS leader (cross-sectional, no sector filter), shared iterative cooldown fix (`e7285db`). Full −0.22R; walk-forward OOS −0.11R; stability −0.03R to −0.25R.

### 2026-12-12 — Exit/stop study: no fix
- ATR-only stop switch, PARTIAL_TRAIL exit mode, `backtest study` (`8a9cc48`). All 14 variants negative after costs; exits are not the main problem.

### 2026-12-12 — Breakout setup built and tested: Gate B failed
- Breakout + setup registry + `--setup` flag (`3574ce1`). Full −0.10R / PF 0.83; walk-forward OOS −0.23R / PF 0.65; stability negative. Before costs +0.02R.

### 2026-12-12 — Gate B failed for trend pullback
- Pause fix (`1483927`): backtests keep trading at 15% DD and list would-be pauses (23, from Aug 2021).
- Full run −0.04R / PF 0.93; walk-forward OOS −0.08R / PF 0.86; stability flat negative. No edge after costs. User chose to test breakout next.

### 2026-12-12 — Step 3.3 code (walk-forward, stability)
- `PullbackParams` (defaults unchanged), `compute_triggers` reuse, `walk_forward` (3y train / 1y test / roll), `stability_variants` (±20% one at a time), overfitting guard; CLI `backtest walk-forward` / `backtest stability`.

### 2026-12-12 — Monte Carlo + Gate B checklist
- `domain/journal/validation.py`: 1,000-reshuffle Monte Carlo (95th pct drawdown, losing streak) and `gate_b` criteria; printed by `backtest run` (`72e6839`).
- Started background chain: F&O bans → first backtest → delivery.

### 2026-12-12 — Gap fixes + Gate A passed
- User approved Gate A and the 15-day safety exit.
- Gap classifier (split-like → auto adjust, crash-like → keep, unclear → review) and ETF exclusion via ISIN (`b0c7b9c`). Reran symbols/adjust/universe.
- `data validate 2016→2026`: 0.036% missing, 0 blocking days. Known splits smooth. Ticked Steps 1.1, 1.2, 1.4, 1.5, 1.6 (1.3 waits for delivery).

### 2026-12-12 — Backtest loader + real data runs
- `prepare_backtest_data`, `backtest run` (stats overall / by year / by regime, CSVs). Committed `8e62cc2`.
- Stopped the slow delivery download; applied migrations; ran adjust (888 actions, 3,003 suspects), universe (median 287/day), events (120,786), index backfill (nothing left).

### 2026-12-12 — Backtest engine core
- ADR 0004: one event-driven backtester reusing domain rules, no vectorbt. Engine (`_Simulation`), `r_stats`/`max_drawdown`. Tests cover target, stop, gap through stop, same-day stop, time stop, max hold, entry skips and every signal filter.
- Step 2.6 committed and pushed as `3c900c5`; score scales confirmed.

### 2026-12-12 — Step 2.6 score (done); build Phase 2 complete
- User confirmed the score scales.
- `component_scores`, `total_score` (weights rescale over available parts), `score_signal`, `rank_signals` (top 5).
- Step 2.5 committed and pushed as `ed10983`.

### 2026-12-12 — Step 2.5 event filter (done)
- User confirmed one weekday of holiday slack.
- `holding_window`, `event_reasons` (results / board meeting / ex-date known by T inside the window; news and sentiment hooks for the AI phase).
- Step 2.4 committed and pushed as `7a003eb`; pullback assumptions confirmed.

### 2026-12-12 — Step 2.4 trend pullback (done)
- User confirmed all four pullback assumptions.
- Vectorised setup with features; added one-signal-per-pullback after real data showed back-to-back triggers. ~5 signals per stock per year on three no-split stocks.
- Step 2.3 committed and pushed as `9345b54`; Financial Services exempt from D/E.

### 2026-12-12 — Index backfill + Step 2.3 quality filter (done)
- `data backfill-indices` (yfinance ^NSEI/^INDIAVIX, only missing days, never overwrites NSE); ran to 2024-06-30.
- Gate 2: `quality_reasons` (universe, F&O ban, ASM/GSM, fundamentals with live-only switch); ban archive ingest (`--what fno-ban`); daily surveillance snapshot with a snapshots table so an empty list is distinguishable from "never checked".
- User decision: "Financial Services" exempt from the D/E < 1 rule.
- Step 2.2 committed and pushed as `4e43bee`.

### 2026-12-12 — Step 2.2 regime (done)
- `classify_regime` / `regime_series` (spec rules, missing input = no trades), `regime_history` use case, `signals regime` CLI. Checked on real data: 2020 crash bearish Mar–Jul; 2022 mixed. Found the 2015 index-file gap.
- Step 2.1 committed and pushed as `64bdd55`.

### 2026-12-12 — Step 2.1 indicators (done)
- User confirmed: swing low = 10 bars; regime v1 without FII/DII (FII/DII later as a regime-only input).
- Own pandas indicators (SMA, Wilder RSI/ATR, volume avg, swing low, 20-day high, 63-day return); pandas-ta moved to dev deps for a cross-check test (matches to 1e-6 after warm-up). Steps 2.7 committed and pushed as `23a3a2a`.

### 2026-12-12 — Step 2.7 risk engine (done)
- Gate rule relaxed (CLAUDE.md): code may be written before a gate passes; results may not be relied on.
- `domain/risk/`: `RiskSettings` (spec values + 4 marked assumptions), `CostModel`/`round_trip_costs` (charges vs slippage), stop/target/entry zone/size with tick rounding, portfolio caps and risk budget (regime, drawdown brake, weekly limit, open-risk cap), gap-aware `exit_fill`, `plan_trade` → `TradeCard` or reject reasons.
- User confirmed all four risk ASSUMPTIONS (swing-low tick buffer, 8% clamp, entry zone, cost filter on charges only).
- Found a spec contradiction: STT + 0.1% slippage each side ≈ 0.44% of value, so a 0.3% cost filter including slippage rejects every trade. Filter now uses charges only (assumption 4).

### 2026-12-12 — Pre-commit fix
- The pre-commit hook pinned ruff v0.6.9; it did not know rule PLC0415, so it deleted valid `noqa` comments on every commit and the committed code failed `make check`. The hook now runs the project's own ruff from inside `backend/` (same version and config as `make check`). Restored the three `noqa` lines.

### 2026-12-12 — Plans added
- Added `docs/phase-1-5-basic-alerts.md` and `docs/phase-2-ai-decision-engine.md`; roadmap table at the top of `BUILD_STEPS.md`; old "Later" items moved to "Roadmap Phase 3".
- Added this progress log and the CLAUDE.md rule to keep it.

### 2026-12-12 — Step 1.6 events + fundamentals (code done)
- NSE board meetings with announcement time; ex-dates from corporate actions (known 7 days before, SEBI notice). `blocking_events()`.
- Weekly dated yfinance fundamentals snapshots incl. sector/industry; `latest_known()`.
- Migrations: events (`known_from`), fundamentals (snapshot shape). Alembic post-write hooks: ruff fix (ignores F401) + format.

### 2026-12-12 — Step 1.5 validation (code done)
- Missing candles, >20% adjusted moves, required indices, yfinance close gap on a seeded 30-stock sample, freshness. `data validate` (day / range). Issues CSV in `data/review/`.

### 2026-12-12 — Step 1.4 universe (code done)
- Point-in-time universe stored in `universe_daily`; `data universe`.

### 2026-12-12 — Steps 1.1–1.3 data (code done)
- Archive client (rate limit, retries, raw cache), bhavcopy both formats, indices + VIX, MTO delivery, corporate actions (NSE parser), adjustment factors.
- First full price run stopped on 2020-07-13 (`13-Jul-20` date). Fixed; any parse error now fails only its day.

### 2026-12-12 — Phase 0 done
- Skeleton, tooling (uv, ruff, mypy strict, import-linter, pytest, pre-commit, CI), core kernel, domain models, SQLAlchemy + Alembic persistence, CLI.
