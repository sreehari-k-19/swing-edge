# Swing Edge — Architecture

Clean (hexagonal) architecture in one Python app. Business rules sit in the middle and know nothing about databases, APIs, NSE, or AI vendors. Everything outside plugs in through interfaces. This is what lets v1 stay small and still split into services (Go gateway, live service) later without a rewrite.

## 1. The four layers

```mermaid
flowchart LR
    E[entrypoints<br/>API · CLI · jobs] --> A[application<br/>use cases · ports · backtest]
    I[infrastructure<br/>DB · NSE · yfinance · RSS · FinBERT · LLM · Telegram] -. implements ports .-> A
    E --> I
    A --> D[domain<br/>pure rules]
    I --> D
```

| Layer | Folder | What lives here | May import |
|---|---|---|---|
| **domain** | `swing_edge/domain/` | Entities, value objects, pure rules: regime, setups, scoring, sizing, stops, costs, journal stats | `core` only. Std lib, pandas, numpy. **No I/O.** |
| **application** | `swing_edge/application/` | Use cases (one per action), ports (Protocols), backtest engine + validation | `domain`, `core` |
| **infrastructure** | `swing_edge/infrastructure/` | Adapters that implement ports: SQLite repos, NSE/yfinance clients, RSS, FinBERT, Ollama/Gemini, Telegram | `application`, `domain`, `core` |
| **entrypoints** | `swing_edge/entrypoints/` | FastAPI routers, Typer CLI, scheduler jobs. Wire adapters into use cases (composition root) | everything |

`core/` is the shared kernel: config, logging, errors, clock. Every layer may use it; it imports nothing from the others.

**Dependency rule:** arrows point inward only. Domain never imports application, infrastructure or entrypoints. Enforced by `import-linter` in CI (see `backend/pyproject.toml`).

## 2. Folder structure

```
swing-edge/
├── CLAUDE.md                     # rules Claude follows
├── README.md
├── Makefile                      # make setup | test | lint | run
├── .env.example                  # every setting, no real secrets
├── docs/
│   ├── ARCHITECTURE.md           # this file
│   ├── BUILD_STEPS.md            # step-by-step plan + progress
│   └── adr/                      # one file per big decision
├── backend/
│   ├── pyproject.toml            # deps + ruff + mypy + pytest + import-linter
│   ├── alembic.ini
│   ├── migrations/               # Alembic DB migrations (versions/)
│   ├── src/swing_edge/
│   │   ├── core/                 # config.py, log.py, errors.py, clock.py
│   │   ├── domain/
│   │   │   ├── market/           # Candle, Symbol, Regime, indicators, regime rules
│   │   │   ├── signals/          # Signal, gates, setups (trend_pullback.py), scoring
│   │   │   ├── risk/             # sizing, stops, costs, portfolio limits, TradeCard
│   │   │   └── journal/          # Trade, R-multiple, expectancy, stats
│   │   ├── application/
│   │   │   ├── ports/            # PriceRepository, NewsSource, Notifier, LlmClient …
│   │   │   ├── use_cases/        # ingest_daily_data, run_daily_scan, build_trade_cards,
│   │   │   │                     # log_fill, import_tradebook, weekly_review
│   │   │   └── backtest/         # event engine, walk_forward, monte_carlo, reports
│   │   ├── infrastructure/
│   │   │   ├── persistence/      # SQLAlchemy models + repositories
│   │   │   ├── market_data/      # nse_bhavcopy.py, yfinance_source.py
│   │   │   ├── news/             # rss_source.py
│   │   │   ├── ai/               # finbert.py, ollama_client.py, gemini_client.py
│   │   │   └── notifications/    # telegram.py
│   │   └── entrypoints/
│   │       ├── api/              # app.py, routers/, schemas.py, deps.py
│   │       ├── cli/              # `swing-edge data load`, `swing-edge backtest run`
│   │       └── jobs/             # scheduler.py, daily pipeline
│   └── tests/
│       ├── unit/                 # domain + application, fast, no I/O
│       ├── integration/          # real SQLite, recorded HTTP fixtures
│       ├── e2e/                  # full daily pipeline on fixture data
│       └── fixtures/
├── frontend/                     # added in Phase 5 (structure below)
├── scripts/                      # one-off helpers, never imported by app code
└── data/                         # git-ignored: raw files, sqlite db, cache
```

### Frontend (Phase 5)

Feature-based. Each page owns its components, hooks and API calls.

```
frontend/src/
├── app/            # router, providers, layout
├── features/
│   ├── today/      # trade cards, regime badge, data freshness
│   ├── portfolio/
│   ├── journal/
│   ├── performance/
│   ├── backtest-lab/
│   └── system-health/
└── shared/
    ├── api/        # generated OpenAPI client + TanStack Query hooks
    ├── ui/         # shadcn components
    ├── charts/     # Lightweight Charts + Recharts wrappers
    └── lib/        # formatters (₹, %, R), utils
```

## 3. How one daily run flows

```
jobs/scheduler ─► use_cases.ingest_daily_data ─► ports.MarketDataSource (nse → yfinance fallback)
                                               └► ports.PriceRepository.save + validate
               ─► use_cases.run_daily_scan    ─► domain.market.regime
                                               └► domain.signals gates 1–5 ─► list[Signal]
               ─► use_cases.build_trade_cards ─► domain.risk ─► list[TradeCard]
               ─► ports.Notifier.send (telegram)
```

The backtest engine calls the **same** domain functions as the live run. There is one copy of every rule.

## 4. Key design decisions

| Decision | Choice | Why |
|---|---|---|
| Layout | `src/` layout, hexagonal layers | Clear rules, testable core, easy split into services |
| Interfaces | `typing.Protocol` ports | No inheritance coupling; fakes in tests are trivial |
| Domain objects | frozen `@dataclass(slots=True)` | Immutable, fast, no framework in the domain |
| API / config models | Pydantic v2, pydantic-settings | Validation at the edges only |
| Money | `Decimal` in risk, costs, journal | No float rounding in rupees or quantity |
| Prices / indicators | pandas `float64` | Speed; converted to `Decimal` at the risk boundary |
| DB | SQLAlchemy 2.0 + Alembic on SQLite | Same code moves to PostgreSQL by changing the URL |
| Time | All timestamps stored UTC; market dates as `date` in IST; `Clock` port | No time-zone bugs; tests can freeze time |
| Logging | `structlog` JSON logs | Searchable job logs, one line per event |
| CLI | Typer | One command per use case |
| Errors | Typed exceptions in `core/errors.py` | Callers handle known failures; no bare `except` |

Big changes to this table get a new ADR in `docs/adr/`.

## 5. Quality bar

- `ruff` (lint + format), `mypy --strict`, `import-linter`, `pytest` must all pass. Run with `make check`.
- Coverage: `domain/risk` 100%, `domain` 90%+, overall 80%+.
- Risk maths gets property-based tests (`hypothesis`), e.g. "loss at stop never exceeds the risk budget".
- Every bug fix starts with a failing test.
- CI (GitHub Actions) runs `make check` on every push.
