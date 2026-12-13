# ADR 0006: AI engine models, news source and optional dependencies

Date: 2026-12-13 · Status: Accepted (user approved the Phase 2 plan and its 4 open points)

## Context
Phase 2 (`docs/phase-2-ai-decision-engine.md`) adds a news history, FinBERT sentiment,
a LightGBM re-ranker and a Gemini news check to strategy v2 (monthly momentum).
The Mac is an Apple M4 with 16 GB; the user wants no paid APIs.

## Decision
- **Local models:** LightGBM (re-ranker) and FinBERT (`ProsusAI/finbert`, sentiment).
- **Cloud LLM:** Gemini free tier, Flash model named in config. Prompts carry public facts
  only (never capital, quantities or account details); every call cached by prompt hash.
  No LLM fallback in v1: cards say "AI not run".
- **News source:** NSE corporate announcements (public JSON, no cookies). Verified
  2026-12-13: a 7-day window returns all filings (about 2,000), and history goes back to
  at least 2016 with exact announcement times, so the history is point-in-time.
- **Google News RSS: not used.** Its feed terms allow only rendering in a personal feed
  reader; storing, scoring and sending headlines to an LLM goes beyond that.
- **Point-in-time rule:** a filing after the 15:30 IST close counts as known the next day.
- **Dependencies:** `lightgbm`, `torch`, `transformers`, `google-genai` go in an optional
  `ai` dependency group, added at the step that first needs each one. The news collector
  needs none (stdlib JSON + gzip). `feedparser` is dropped with Google News.

## Consequences
- News history can be backfilled (2016 →), so FinBERT features can be tested in the
  walk-forward later instead of waiting 6–12 months.
- The core system (`make setup`, `make check`) stays light; AI parts are optional.
- Filings are formal and dry compared with press news; FinBERT on filings may be weaker.
  Gate AI-1 decides whether sentiment helps at all.
