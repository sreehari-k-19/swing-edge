# Phase: lane compare + ideas borrowed from india-stock-ai

Date: 2026-12-15 · Status: C1, C3, C4, C5 done; C2 core done (ADR 0013 Proposed); C6 blocked. See BUILD_STEPS.

## Why
Several lanes are tracked on paper: v2 (live rules), v3 (chance swing, failed its gate),
AI pick list (ADR 0008), AI full plan (ADR 0009 C). Nothing shows them side by side on
the same dates and costs. Also, a review of the public repo `india-stock-ai` gave a few
ideas worth adding as **information only** (no signals, no weight changes).

## What we do NOT copy
- LLM BUY/SELL and price targets (CLAUDE.md §5: the AI never sets targets).
- yfinance live data (no point-in-time, look-ahead and survivor bias).
- Keyword routing, guessed DCF numbers, Markowitz weights (overfit; sizing stays fixed).

## Steps (one at a time; each ends with `make check` green)

**C1 — Lane compare table.** Read-only use case + API + dashboard table: v2, AI picks,
AI plan (and v3 if it has data) on the same dates, same costs, same benchmark. Columns:
return, max drawdown, trades, win rate, days tracked, and a "too early" mark under
3 months. Done when: one table shows all lanes; a lane with no data shows "nothing yet".

**C2 — Veto lane (needs ADR 0012-style amendment to 0009 first, user approves).** The
LLM may only mark a v2 pick "skip" with a reason. Paper lane = v2 picks minus vetoes,
tracked next to plain v2. The LLM never adds a stock, never sets price, size or stop.
Done when: veto answers are saved with a prompt hash before the open; the scorecard
shows v2 vs v2-with-vetoes.

**C3 — Portfolio risk panel (info only).** Domain functions in `domain/risk/` (Decimal,
hypothesis tests): beta vs Nifty, VaR 95%, CVaR, max drawdown, volatility, and a
correlation matrix of the current picks (same-sector warning). Shown on the Portfolio
page. Done when: numbers match a hand-checked fixture; 100% coverage on the new risk code.

**C4 — Peer compare + contradictions line (info only).** Stock page shows P/E, P/B, ROE,
margin and growth against sector peers from our own point-in-time data. AI advice notes
(ADR 0009 A) get one "contradictions" line (e.g. strong momentum but weak results).
Done when: both show next to the card; neither changes a pick.

**C5 — OBV and ADX in the lab (research only).** Add as lab score options; they pass the
lab gate (walk-forward, ±20% stability) or are dropped. No live use without an ADR.

**C6 — "What growth does the price imply" (info only, last).** Reverse DCF shown as a
plain-words line; never a verdict. Skip if C1–C5 take long.

## Rules kept
- v2 live parts are not touched. All new lanes are separate, paper only.
- No real money on any new lane until its own gate and the user's approval.
- Fair compare: same universe, T+1 open fills, same costs. LLM lanes only count forward
  (the model knows the past, so old backtests would cheat).
- Money in `Decimal`; no `date.today()` in domain; tests first for risk code.
