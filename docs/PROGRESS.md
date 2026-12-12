# Progress log and handover

**Read this first in a new session.** Update it after every step (rule in `CLAUDE.md`).
Newest entries at the top of the log. Keep "Current state" accurate; it is the handover.

---

## Current state (updated 2026-12-12)

**Where we are:** Roadmap Phase 1. Build Phase 1 (data): Steps 1.1–1.6 coded and tested, **not ticked** (need the real data runs below). Build Phase 2 started in parallel (user decision: code may run ahead of a gate; results may not): **All of build Phase 2 (Steps 2.1–2.7) coded and tested.**

**Running / pending data work**
1. A background job (started 2026-12-12 ~11:00 IST) runs, in order: `data load --start 2015-01-01` (prices resume from 2020-07-13, then indices, then delivery) → `data adjust` → `data universe --start 2015-01-01`. Log: `data/pipeline.log` (lines with `exit=` show each command's result).
2. **After that job finishes** (check `data/pipeline.log` for three `exit=` lines):
   - `cd backend && uv run swing-edge db upgrade` (three migrations pending: events, fundamentals, fno_ban + surveillance)
   - `uv run swing-edge data load --what fno-ban --start 2015-01-01` (~40 min) and `uv run swing-edge data surveillance` (then daily)
   - `uv run swing-edge data backfill-indices --start 2024-06-30` (index days after the earlier backfill)
   - `uv run swing-edge data events --from-year 2015`
   - `uv run swing-edge data fundamentals`
   - `uv run swing-edge data validate --start 2015-01-01` gives the **Gate A** numbers
   - Spot-check: ~245 trading days per year; adjusted charts of 3 known split stocks are smooth (e.g. RELIANCE 2024-10-28 bonus); universe size per day (expect a few hundred)
   - The user reviews `data/review/corp_action_suspects.csv`
3. Then tick Steps 1.1–1.6 in `docs/BUILD_STEPS.md` if their checks pass, and present **Gate A** to the user. **Wait for approval** before build Phase 2.

**Next step to build:** Step 3.1+3.2 (merged, ADR 0004): data loader from the DB and a `backtest run` command. Engine core is done. Results are not trusted until Gate A passes. Gate A still has to pass before any backtest result is trusted.

**Waiting on the user**
- Confirm backtest ASSUMPTION: safety exit after 15 trading days (no trailing exit in v1).
- Missing plan text: Phase 1.5 "Module structure"; Phase 2 AI plan section 9 (rest) and "Build order".
- Open points at the top of `docs/phase-2-ai-decision-engine.md` (10-day label barrier vs 7-day time stop, etc.).
- Commit: the user committed Phases 0–1 as `e3b53f2`, `67c6134`, `52f55c0` on `phase-0-setup`. Uncommitted: the pre-commit fix (below) and the three restored `noqa` lines. Commit only when the user asks.

**Health:** `make check` green, 369 tests, coverage 99.8%; `domain/risk/` 100%.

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
