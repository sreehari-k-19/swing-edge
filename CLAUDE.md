# CLAUDE.md — Rules for Claude on Swing Edge

Personal NSE swing-trading decision-support tool. The system suggests trades. The human places every order by hand.

Read first, in this order:
0. `docs/PROGRESS.md`: **handover log**. Current state, what is running, the next step, what waits on the user.
1. `docs/BUILD_STEPS.md`: what to build and in what order. Includes progress.
2. `docs/ARCHITECTURE.md`: where code goes and the layer rules.
3. `AI Swing Trading Helper Professional Build Plan.md`: the full spec (rules, numbers, thresholds).
4. `docs/phase-1-5-basic-alerts.md`: basic live alerts (after the core system).
5. `docs/phase-2-ai-decision-engine.md`: the AI decision engine plan (after Phase 1.5).
6. `docs/strategy-proposal-v2.md` + ADR 0005: **the live strategy is now monthly momentum (v2)**; the swing setups are research only.
7. `docs/phase-ai-strategy-lab.md` + ADR 0007: AI strategy lab (research only; the LLM fills a typed spec, never writes code).
8. ADR 0008: AI pick list. ADR 0009: AI advice notes (A), tested exit/size rules in the lab (B), AI full trade plan within hard limits (C).
9. `docs/phase-v3-chance-swing.md` + ADR 0011: v3 "trade on chance" swing, research next to v2 (v2 stays live).
   ADR 0008 detail: AI pick list. The AI may choose 5 stocks from the momentum top 40 for a separate, "untested" list tracked on paper; sizing, entry and holding stay fixed formulas.

## 1. Working the build steps

- Work on **one step at a time**, in order. Find the first unchecked step in `docs/BUILD_STEPS.md`.
- At the start of a step, say which step it is and its "Done when" check.
- A step is done only when its "Done when" check passes **and** `make check` is green. Then tick its box in `docs/BUILD_STEPS.md`.
- **Gates (A, B, C, D) guard trust in results, not coding.** Code for the next phase may be written and unit-tested before a gate passes (user decision, 2026-12-12), but nothing may *rely on* unpassed results: no backtest conclusions before Gate A, no live suggestions before Gate B, no real money before Gate C. Show gate numbers to the user and wait for their approval to pass a gate.
- If a gate fails, report the numbers plainly and propose fixes. Never tweak parameters just to pass a gate. A change counts only if it holds in walk-forward out-of-sample tests and in the ±20% stability test.
- Do not build ahead (no UI before Gate B, no ML ranker before paper trading passes) unless the user asks.
- If the spec is unclear or two documents disagree, ask. Do not guess trading rules. The spec is the source of truth for numbers; BUILD_STEPS is the source of truth for order.
- At the end of a session, tick finished boxes and add a one-line `Note:` under the current step in `docs/BUILD_STEPS.md` with any blocker or next action, so the next session can pick up cold.
- **After every step (or any big change), update `docs/PROGRESS.md`:** rewrite "Current state" (where we are, running jobs, next step, what waits on the user, test count) and add a short dated entry at the top of the log. Record new data facts and decisions there too. A new session must be able to continue from that file alone.

## 2. Architecture rules (enforced by import-linter)

- `domain/` is pure: no DB, HTTP, file, env or clock access. Only `core`, std lib, pandas, numpy and pandas-ta. Pass "today" in as an argument; never call `date.today()` or `datetime.now()` in domain code.
- `application/` talks to the outside world only through Protocols in `application/ports/`.
- `infrastructure/` implements ports. It contains no trading rules.
- `entrypoints/` only parses input, wires dependencies, calls a use case and formats output. No business logic in routers, CLI commands or jobs.
- One copy of every rule. Live run and backtest call the same domain functions.
- Modules share typed dataclasses, never global state.
- New dependency or big design change: explain why, ask first, then add an ADR in `docs/adr/`.

## 3. Coding standards

- Python 3.12, full type hints, `mypy --strict` clean. No `Any` unless justified in a comment.
- `ruff format` + `ruff check`. Max function length about 40 lines; split if longer.
- Names: `snake_case` for functions and modules, `PascalCase` for classes, `UPPER_CASE` for constants. Name things in trading terms from the spec (`stop_loss`, `risk_per_trade`, `r_multiple`).
- Domain objects: `@dataclass(frozen=True, slots=True)`. Pydantic only at the edges (API, config, LLM output).
- Money and quantity: `Decimal`. Never use float for rupees in `risk/` or `journal/`. Quantity rounds **down**.
- Magic numbers go in a config or a named constant that cites the spec (e.g. `MAX_STOP_PCT = Decimal("0.08")  # spec: risk engine`).
- Errors: raise typed errors from `core/errors.py`. No bare `except`. No silent fallbacks; log a warning when a fallback runs.
- Logging: `structlog`, with key-value context (`symbol=`, `date=`, `job=`). No `print` in app code.
- Docstrings on public functions: one line on what it does and, for trading rules, which spec section.
- Keep comments short. Explain *why*, not *what*.

## 4. Testing

- Write the test first for domain and risk code.
- `tests/unit` holds fast tests with no I/O, using fakes for ports. `tests/integration` uses real SQLite and recorded HTTP fixtures; never call live NSE or APIs in tests.
- `domain/risk` needs 100% coverage plus `hypothesis` property tests.
- Every bug fix comes with a test that fails before the fix.
- Run `make check` before saying anything is done. Report real output; if something fails, say so.

## 5. Trading safety (never break these)

- **Never** write code that places, modifies or cancels broker orders. Broker APIs are read-only.
- **No look-ahead bias:** a signal on day T uses data up to T's close only. Fills happen at T+1 open or later. Gaps past the stop fill at the open price. Fundamentals count as known 60 days after quarter end.
- Use the point-in-time universe, including delisted stocks.
- Risk rules override signals. Never loosen a risk limit to get more trades.
- No new buys of stocks on NSE's ASM/GSM surveillance lists that day (user, 2026-12-14); held ones are kept and alerted.
- The AI never sets entry, stop, target or quantity. Scoped exceptions: ADR 0008 (it may choose stocks for the separate, untested AI pick list) and ADR 0009 (in the separate "AI full plan" list only, it may set size 5–30%, stop 10–25% below entry, hold 2–3 weeks (ADR 0016) and buy-or-skip, all bounds enforced by code). The AI never sets a price target: the AI lanes carry a profit target only as a formula from the stop (fill + 2 x the stop distance, ADR 0016). Never orders. ADR 0013 (separate paper-only "veto lane": the AI may only mark stocks of a v2 card as skip, at most 5, never add a stock or set any number). ADR 0014 (separate paper-only "AI swing lane": on a dashboard button, any day, same limits as ADR 0009 C plus at most 5 open and a 30-day re-buy cooldown; the target is the ADR 0016 formula, never the AI's; never orders). ADR 0015 (paper-only "live watch" inside the API server: waiting v2 cards and AI swing plans fill at the Upstox live price; no new strategy, never orders). LLM output must be JSON validated by Pydantic, and the system must still run if the LLM is down.
- Do not change strategy weights or thresholds without a walk-forward test and the user's approval.
- No promises of returns in UI text, alerts or docs.

## 6. Secrets and data

- Secrets live only in `.env`, git-ignored. Add every new setting to `.env.example` with a fake value.
- Never commit `data/`, `.db` files or downloaded raw files.
- The API binds to `127.0.0.1` only until auth and HTTPS are added.
- Be polite to data sources: cache every raw download in `data/raw/`, never fetch the same day twice, rate-limit NSE requests, and retry with backoff.
- Dates: store timestamps in UTC; market dates are `date` objects in IST. Skip NSE holidays using the trading calendar, never weekday maths alone.

## 7. Git

- Commit or push only when the user asks.
- Small commits, one step or sub-step each. Use Conventional Commits: `feat(risk): position sizing with 20% cap`.
- Branch per phase: `phase-1-data`, `phase-2-signals` …

## 8. Commands

```
make setup     # create venv, install deps, pre-commit
make check     # lint + typecheck + arch + test (must be green)
make test      # pytest only
make fmt       # auto-format
make arch      # import-linter layer check
make db-upgrade  # apply DB migrations
make schedule-install  # launchd: daily 18:30 + morning reminder 08:45 (user runs it)
make dev        # API + dashboard together (Ctrl+C stops both)
make api        # read-only API on 127.0.0.1:8000 (docs at /docs)
make web-dev    # dashboard on http://127.0.0.1:5173 (needs `make api`)
make web-check  # frontend typecheck + lint + tests
cd backend && uv run swing-edge data load --start 2015-01-01  # NSE daily files (resumable)
cd backend && uv run swing-edge data adjust  # splits/bonus factors
cd backend && uv run swing-edge data universe --start 2015-01-01  # point-in-time universe
cd backend && uv run swing-edge data events  # results, board meetings, ex-dates
cd backend && uv run swing-edge data fundamentals  # weekly snapshot
cd backend && uv run swing-edge data news --start 2016-01-01  # NSE filings as news (resumable)
make setup-ai   # optional AI libraries (torch, transformers); make check-ai runs real-model tests
cd backend && uv run --group ai swing-edge ai sentiment  # FinBERT on unscored news, newest first (resumable)
cd backend && uv run --group ai swing-edge ai news INFY   # one stock: latest filings + mood (informs only)
cd backend && uv run --group ai swing-edge ai check INFY  # one stock: AI news check (informs only)
cd backend && uv run --group ai swing-edge ai picks --make   # AI pick list (ADR 0008, untested); --score = paper scorecard
cd backend && uv run --group ai swing-edge ai plan --make    # AI full plan (ADR 0009 C, untested, hard limits); --score
cd backend && uv run --group ai swing-edge ai veto --make     # AI veto of the latest v2 card (ADR 0013, remove only); --score
cd backend && uv run swing-edge chance paper-init --capital N | paper | switch on|off   # v3 paper lane (research, ADR 0011)
cd backend && uv run swing-edge lab example | run FILE | baseline | trials | propose "idea"   # AI strategy lab (ADR 0007)
cd backend && uv run swing-edge backup   # compressed copy (.db.gz, newest 7 kept); restore: swing-edge restore FILE NEW.db
cd backend && uv run swing-edge ai dataset --start 2016-01-01 --end 2026-11-30  # re-ranker training rows
cd backend && uv run --group ai swing-edge ai rerank-gate --start 2016-01-01 --end 2026-11-30  # Gate AI-1
# torch (FinBERT) and LightGBM must never load in the same process on macOS (OpenMP clash).
cd backend && uv run swing-edge data validate  # exit 1 if signals must be blocked
cd backend && uv run alembic revision --autogenerate -m "msg"  # new migration after ORM change
```

- Always run Python through `uv run` inside `backend/` (or the make targets). Never use the system `python3`: it is 3.9 and too old.
- Frontend (`frontend/`, Phase 5): React + Vite + TypeScript 5.9 (strict, `noUncheckedIndexedAccess`), Tailwind, TanStack Query, Recharts; pnpm. TypeScript is pinned to 5.9 because `openapi-typescript` does not support TypeScript 7 yet.
  - Feature folders under `src/features/`; shared code in `src/shared/` (api, lib, ui). No business rules in the frontend: it only displays what the API returns.
  - API types are generated, never hand-written: `make web-api-types` after any API change, and commit `schema.d.ts` + `openapi.json`.
  - Money arrives as strings; format it, never do money maths in the browser.
  - Charts follow the dataviz skill: one axis, palette roles from `src/app/styles.css` (light and dark), legend + direct labels, hover tooltip, a table view.
  - 404 means "nothing yet" (empty state); other errors show an alert.
  - `make web-check` (typecheck + oxlint + vitest) must be green, like `make check`.
