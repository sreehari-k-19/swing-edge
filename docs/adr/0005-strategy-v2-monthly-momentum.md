# ADR 0005: Strategy v2 is a monthly momentum portfolio

Date: 2026-12-12 · Status: Accepted (decided by the user)

## Context
The spec's three swing setups (trend pullback, breakout, RS leader) failed Gate B out-of-sample on NSE data from 2016 to 2026; 14 exit and stop variants failed too. With 5 to 15 day holds and tight stops, the edge before costs (≤ ~0.10R) is smaller than the cost per trade (~0.12R). See BUILD_STEPS Gate B notes and `docs/strategy-proposal-v2.md`.

## Decision
- v2 strategy: **monthly 6-1 momentum ranking**, top 15–20 stocks equal weight, rank buffer (exit only below rank 30), regime filter (no new buys when Nifty < 200 DMA or VIX > 24), drawdown brake, no tight per-trade stop. Details in `docs/strategy-proposal-v2.md`.
- **v2 Gate B** is portfolio-based: CAGR after costs > Nifty 200 + 3%/yr, Sharpe > 0.8 and above the benchmark, Monte Carlo 95th-percentile drawdown < 30%, profitable in ≥ 6 of 9 test years, stable at ±20% on lookback, portfolio size and buffer.
- The three swing setups stay in the code for research only; they never drive live suggestions.
- Risk formulas for sizing are replaced at portfolio level (equal weight, caps); costs, regime gate, data and validation tools are unchanged.

## Consequences
- The daily workflow becomes monthly (rebalance cards after month-end), plus daily data checks.
- The trade-card risk engine stays for research; a portfolio backtester and portfolio statistics are added.
- Phase 1.5 alerts and the Phase 2 AI plan were written for swing trades and must be revisited for v2 before they are built.

## Amendment 2026-12-12: relative drawdown check (user decision)
The Gate B v2 drawdown check "Monte Carlo 95th-percentile drawdown < 30%" is replaced by "**below the benchmark's** Monte Carlo 95th-percentile drawdown on the same test and period".

Reason: on the same monthly-reshuffle test, simply holding Nifty 200 scores about 40% (2019–2026: 40.1%; Nifty 50: 39.4%), so the absolute 30% was stricter than the market itself. Momentum v2 out-of-sample scored 33.4%, with a real max drawdown of 29.5% vs Nifty's 38.2%. This was decided openly after seeing the results, recorded here as such; paper trading (Gate C) re-checks drawdown on live data.

Also tested and rejected: the enforced drawdown brake (CAGR fell from 22% to 6.8%; the walk-forward never chose it). Momentum variants logged in total: 10.
