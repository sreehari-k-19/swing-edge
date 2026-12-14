# ADR 0007: AI strategy lab (research only)

Date: 2026-12-13 · Status: Accepted (user approved 2026-12-13, with the answers below)

## Context
The user liked one idea from the open-source Vibe-Trading project (HKUDS): an LLM turns a
plain-language idea into a strategy and backtests it. We read its code on 2026-12-13:

- The LLM writes Python `SignalEngine` code that the backtester imports and runs.
  A safer "declarative" path exists, but only for `buy_and_hold` and `sma_cross`.
- Its validation (Monte Carlo trade shuffle, bootstrap Sharpe, 5 time windows) checks one
  finished backtest. Its own docstring says the window test is "not ... OOS testing".
  Nothing counts how many ideas were tried, so a lucky strategy can pass.
- Its sentiment is a word-list scorer; we already have FinBERT on point-in-time NSE filings.

Our rules (CLAUDE.md §5) say the AI never sets entry, stop, target or quantity, strategy
changes need walk-forward tests and the user's approval, and the system must run without
the LLM. The swing setups already showed that many ideas can look good in-sample and fail
out-of-sample (ADR 0005).

## Decision (proposed)
1. **Research only.** The lab proposes and tests strategies. It never produces live
   suggestions. A lab strategy reaches live cards only through the normal path: gates,
   paper trading and the user's approval, then its own ADR.
2. **The LLM fills a typed form, it does not write code.** A Pydantic `StrategySpec`
   (validated at the edge) maps to a frozen domain dataclass built from existing,
   tested blocks: universe filter, ranking score (weighted momentum, 52-week-high
   distance, volatility, trend vs DMA, FinBERT news mood, event filters), portfolio size,
   rebalance period, rank buffer, regime filter. No generated code is ever executed.
3. **Same engine as live.** Specs run through the existing portfolio backtester with
   costs, the point-in-time universe (delisted included) and no look-ahead.
4. **Every try is logged.** Each spec, its hash, the prompt and its results append to
   `data/review/lab_trials.csv`, failures included. The pass bar rises with the number of
   trials (deflated Sharpe ratio), so luck from many tries is priced in.
5. **Gates.** A spec must pass the v2 Gate B rules (walk-forward OOS, ±20% stability on
   its own parameters, Monte Carlo drawdown vs benchmark) **and** beat momentum v2 after
   the trial-count penalty. Passing makes it a *candidate*, nothing more.
6. **No clean history is left as a holdout.** 2016–2026 has already been studied by us, so
   history can only screen ideas. The real holdout for a candidate is forward paper
   trading next to momentum v2.
7. **LLM.** Reuse the Gemini → Ollama analysts (ADR 0006). Prompts hold public facts and
   the block catalogue only. The lab runs fine with no LLM: a user can fill the form
   by hand.
8. **Per-group rules, never per-stock rules.** A spec may use a different ranking or
   filter per group: sector, volatility bucket (by the 60-day volatility the dataset
   already computes) or market regime. Group membership is point-in-time (known at the
   rebalance date). Each group must hold enough stocks to test fairly; the minimum is a
   named constant set when the lab is built. Per-stock rules are not allowed: one stock
   has too few trades over 2016–2026 to tell skill from luck. Each group's parameters
   count toward the ±20% stability test and each per-group variant counts as a trial.
9. **One strategy decides each trade.** The AI does not pick a strategy per trade. Live
   cards come from the approved strategy (today: momentum v2). If a second one is ever
   approved, each card line names its source strategy.

## Consequences
- No new dependency. New code: `domain/lab/` (spec, scoring), a `run_lab_trial` use case,
  a `swing-edge lab` CLI. Fits the existing layers.
- Most AI ideas will fail. That is the expected and useful outcome.
- Timing: paper trading (Gate C) for momentum v2 starts first and is not delayed by this.

## User answers (2026-12-13)
- Trial budget: **50 specs per quarter**.
- Rebalance: **monthly only** (short holds lost to costs, ADR 0005).
- Screening period: **same walk-forward as v2** (2019–2026 test years).
- Per-group rules (sector, volatility, regime): **allowed**; per-stock rules: not allowed
  (user approved 2026-12-13, point 8).

## Open points answered at L0 (2026-12-13)
1. **Sector groups:** left out of v1 (no point-in-time sector history). Groups: volatility
   bucket and regime only.
2. **Limits:** `MAX_BUFFER_RANK = 40`, `MAX_BLOCKS = 4`, `MIN_DSR = 0.95`,
   `MIN_GROUP_SIZE = 50` stocks.
3. **News mood block:** `NEWS_MOOD_30D` is refused by `lab run` until FinBERT covers
   ≥ 95% of filings from 2016.
4. **Baseline:** momentum v2. A spec must beat its OOS result after the trial-count
   penalty, and pass v2 Gate B against Nifty 200.

## Amendment 2026-12-14: the proposer sees earlier rules, never results
User decision: `lab propose` now shows the model each earlier trial's **rules** (one line:
blocks and weights, filters, top/buffer, stop, hold, size, guard) instead of only names, so
it stops proposing the same rules under a new name. It still sees **no** scores, pass/fail
or verdicts (options "rules + pass/fail" and "full scores" were rejected: they would leak
the test years into the proposals). A proposal with exactly the rules of an earlier trial
is flagged as a repeat (it would be a re-run, not a new counted trial).
