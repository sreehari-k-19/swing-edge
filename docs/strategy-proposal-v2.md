# Strategy proposal v2: monthly momentum ranking

Status: **accepted by the user 2026-12-12** (ADR 0005): direction, portfolio settings and v2 Gate B as below; swing setups kept for research only.

## Why change

The three setups in the spec (trend pullback, breakout, RS leader) all failed Gate B on NSE data from 2016 to 2026, both in-sample and in walk-forward tests. Fourteen exit and stop variants failed too. In every case the edge before costs was at most about +0.10R per trade, while round-trip costs were about 0.12R (STT, charges and slippage come to about 0.44% of the position, against a stop about 4% away). **With 5 to 15 day holds and tight stops, costs take the whole edge.**

So the fix is fewer, longer trades that rely on an effect with real evidence behind it, not more entry rules.

## Proposal: monthly momentum ranking (long only)

| Item | Proposal |
|---|---|
| Universe | Our point-in-time universe (turnover ≥ ₹20 crore, price ≥ ₹50, company shares only). No new data needed. |
| Signal | 6-month return, skipping the latest month (6-1 momentum), optionally scaled by volatility. Rank all universe stocks. |
| Portfolio | Hold the top 15–20, equal weight (cap 10% each, sector cap 3 stocks). |
| Rebalance | Once a month, after the month-end close. A stock leaves only when it drops out of the top 30 (buffer), which cuts turnover. |
| Market filter | Regime gate kept: if Nifty is below its 200 DMA or VIX is above 24, no new buys; the idle money goes to a liquid ETF. |
| Risk | No tight per-trade stop (that is what failed). Risk is controlled by diversification, the market filter and the drawdown brake (half exposure at 10% portfolio drawdown, cash at 15%). |
| Costs | Same cost model. About 40% monthly turnover × 0.44% ≈ 2% a year in costs, compared with ~0.12R per trade today. |

**Why it may work:** cross-sectional momentum is one of the best-documented return patterns, including in Indian equities. NSE runs a *Nifty 200 Momentum 30* index built on the same idea. Our data (adjusted prices, delisted stocks, point-in-time universe) is exactly what an honest test needs.

**Honest caveats:**
- Momentum can crash at market turns (2020 for example). The market filter and the brake exist for that, but drawdowns of 20–30% are still possible.
- This changes the spec's character: from daily 2–15 day swing trades to a monthly portfolio. The daily workflow becomes a monthly one, with ~20 minutes of work per month.
- "R per trade" is the wrong yardstick for a portfolio, so Gate B needs portfolio criteria (below).

## Proposed Gate B for v2 (out-of-sample, walk-forward)

| Check | Must be |
|---|---|
| CAGR after costs | above Nifty 200 total return + 3% a year |
| Sharpe ratio | above 0.8, and above the benchmark's |
| Max drawdown (Monte Carlo 95th percentile on monthly returns) | below the benchmark's on the same test (amended 2026-12-12, ADR 0005; was "under 30%") |
| Profitable years | at least 6 of 9 test years |
| Stability | holds at ±20% on lookback, portfolio size and buffer |

## What it reuses and what is new

- **Reused:** data layer, universe, adjustment, regime gate, costs, walk-forward and Monte Carlo tools, the overfitting guard.
- **New:** a portfolio rebalance backtester (monthly target weights rather than trade cards), portfolio statistics (CAGR, Sharpe, benchmark), and monthly "rebalance cards" instead of daily trade cards.
- **Effort:** about one build phase.

## Decisions needed

1. Accept this direction for v2 (a spec change), or ask for another option?
2. If yes: OK with portfolio size 15–20, monthly rebalance and the v2 Gate B above?
3. Keep the swing setups in the code as research only (no live use)?

## Alternatives considered

| Option | Why not first |
|---|---|
| Longer-hold swing (20–60 days) with wide stops | Still one trade at a time with per-trade costs; partly covered by the exit study, which showed no edge. |
| Short-term mean reversion | Even more trades, so costs hurt more. |
| Add the ML ranker now | The spec is clear: ML cannot create an edge the rules do not have. |
