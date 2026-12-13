# AI strategy lab: build plan

Status: plan written 2026-12-13 from ADR 0007 (Accepted). Build steps L0–L8 below; tick them
in `docs/BUILD_STEPS.md` ("AI strategy lab" section). One step per session is fine.

**Read first:** `docs/adr/0007-ai-strategy-lab.md` (the decision and the user's answers),
`docs/adr/0005-strategy-v2-monthly-momentum.md` (v2 and its Gate B), `CLAUDE.md`.

## What it is, in one paragraph

A research tool. An idea ("momentum, but avoid very volatile stocks") becomes a typed
`StrategySpec`, either filled by hand or proposed by an LLM. The spec runs through the
**same monthly portfolio backtester as momentum v2**, with costs, the point-in-time
universe and no look-ahead. It is tested walk-forward on the v2 test years, at ±20%, and
against momentum v2 itself, with a pass bar that rises with the number of trials. Every
trial is logged. A pass makes a *candidate*; it never touches live cards. Promotion to live
needs paper trading and its own ADR (out of scope here).

## Fixed rules (from ADR 0007 and the user, do not change without asking)

- Research only. No lab code path writes signals, cards, alerts or journal rows.
- The LLM fills a form. **No generated code is ever executed.**
- Monthly rebalance only (month's last trading day, fills at T+1 open, like v2).
- Long only. Equal weight. Regime gate as in v2 (no new buys when weak).
- Trial budget: **50 per calendar quarter**, enforced by code, counted from the trial log.
- Screening period: the v2 walk-forward (3 training years, then the next test year,
  test years 2019–2026), same `_windows` helper.
- Per-group rules allowed (point 8 of the ADR); per-stock rules never.
- The lab must run with no LLM: `lab run` on a hand-written spec file works offline.

## Design

### Domain (`domain/lab/`, pure, test first)

`spec.py`
- `Block(StrEnum)`: the catalogue. Each block is a per-date × per-symbol score panel built
  from data known at the close of T. Start with blocks we already compute or trivially can:
  `MOM_6_1`, `MOM_12_1`, `RET_3M`, `DIST_HIGH_52W`, `DIST_DMA200`, `VOL_60`, `MAXDD_6M`,
  `BETA_126`, `NEWS_MOOD_30D` (FinBERT, see open point 3). Reuse the formulas in
  `domain/ai/dataset.py` and `domain/portfolio/momentum.py`; move shared ones to a common
  place rather than copying (one copy of every rule).
- `Filter(StrEnum)`: optional hard filters, e.g. `ABOVE_DMA200`, `VOL_BELOW_PCTL`,
  `NO_RESULTS_WITHIN_DAYS` (events are point-in-time, ADR 0003).
- `GroupBy(StrEnum)`: `NONE`, `VOL_BUCKET` (terciles of 60-day volatility, recomputed each
  rebalance date from that day's universe), `REGIME` (bullish / neutral / bearish on T).
  `SECTOR` is **not** in v1 (open point 1).
- `WeightedBlock(block, weight)`, `StrategySpec(name, idea, blocks, filters, group_by,
  group_weights, top_n, buffer_rank)`; frozen, slots. Validation in `__post_init__`:
  1–4 blocks, weights in [-1, 1] and not all zero, `top_n` and `buffer_rank` inside the
  limits below, group weights present for every group when `group_by` is not `NONE`.
- `spec_hash(spec) -> str`: stable hash of the canonical JSON (dedupe + log key).

`score.py`
- `block_panel(block, inputs) -> DataFrame` (date × symbol).
- `composite_scores(spec, inputs) -> DataFrame`: on each date, z-score every block across
  that date's universe (within the group when grouped), weighted sum, filters set NaN.
- Key property test: a spec with only `MOM_6_1` at weight 1 must rank stocks exactly like
  `momentum_scores` with the default params.

`gate.py`
- `deflated_sharpe(sharpe, n_trials, n_obs, skew, kurt) -> float` (Bailey and López de
  Prado; use `statistics.NormalDist`, no new dependency). Probability that the true Sharpe
  is above zero after the number of trials.
- `lab_gate(...) -> list[GateCheck]`: all of `gate_b_v2` **plus**
  (a) OOS CAGR above momentum v2's OOS CAGR on the same windows,
  (b) deflated Sharpe probability ≥ `MIN_DSR`,
  (c) stable at ±20% (every variant keeps excess CAGR > 0 vs the benchmark).

Constants (named, cite ADR 0007; values marked *proposed* need the user's OK at step L1):
`MIN_TOP_N = 15`, `MAX_TOP_N = 20` (v2 proposal range), `MAX_BUFFER_RANK = 40` *proposed*,
`MAX_BLOCKS = 4` *proposed*, `MIN_DSR = 0.95` *proposed*, `TRIALS_PER_QUARTER = 50`
(user), `MIN_GROUP_SIZE` *proposed 50 stocks*.

### Backtest (`application/backtest/`)

- `MomentumConfig` gets `scores: pd.DataFrame | None = None`. When set, the simulation
  ranks by this panel instead of `momentum_scores`; top-n, buffer, regime, costs and fills
  stay exactly the same. Property test: v2 spec panel → identical equity curve to
  `run_momentum(MomentumConfig())` on a fixture.
- `lab_validation.py`: `spec_variants(spec)` (±20% on `top_n`, `buffer_rank` and each
  weight, one at a time), `spec_walk_forward(data, inputs, variants)` mirroring
  `momentum_walk_forward` (best training Sharpe → next test year, chained), and the v2
  baseline on the same windows.

### Ports and infrastructure

- `application/ports/models.py`: `StrategyProposer` Protocol
  (`propose(idea: str, catalogue: str, tried: Sequence[str]) -> StrategySpec`) and
  `TrialLog` Protocol (`append(trial)`, `count_since(day) -> int`, `names() -> list[str]`).
- `infrastructure/ai/strategy_proposers.py`: Gemini and Ollama adapters, built like
  `news_analysts.py` (JSON mode / schema, 3 tries with backoff, Pydantic model validated
  strictly, then mapped to the frozen domain `StrategySpec`). Order from `SWING_LLM_ORDER`.
- `infrastructure/persistence/lab_trials.py`: CSV trial log at
  `data/review/lab_trials.csv` (same style as `ai_variants.csv`). Columns: run_at (UTC),
  spec_hash, name, source (`manual` / `llm:<model>` / `baseline`), counted (bool), OOS
  CAGR, Sharpe, max DD, v2 CAGR, DSR, verdict.
- Spec files: `data/lab/specs/<hash>.json`; reports: `data/lab/reports/<hash>.md`.

**Prompt rule:** the proposer sees the block catalogue, the user's idea and the *names* of
earlier specs (to avoid repeats). It never sees test-period results: feeding OOS numbers
back would turn the test years into training data.

### Use cases and CLI

- `application/use_cases/strategy_lab.py`: `propose_spec(...)` (LLM → spec, saved, not
  run) and `run_lab_trial(spec, today, ...)` (checks the quarter budget with `today` passed
  in, runs validation, logs, returns a report dataclass). No clock calls in domain.
- CLI group `swing-edge lab`:
  - `lab propose "idea"` → prints the spec and saves the file. Fails cleanly when no LLM
    answers, and says the manual path still works.
  - `lab run data/lab/specs/<hash>.json` → walk-forward, gate table, trials used x/50.
  - `lab trials` → the log, newest first.
  - `lab baseline` → runs momentum v2 as a spec, logged as `baseline`, not counted.

## Build steps (each needs `make check` green; tests first for domain)

| Step | Work | Done when |
|---|---|---|
| L0 | Branch `phase-lab` from `main` after the current branch is merged. Read ADR 0007, this file, `momentum.py`, `momentum_validation.py`, `domain/ai/dataset.py`. Ask the user the open points below. | Open points answered and recorded in ADR 0007. |
| L1 | `domain/lab/spec.py` + constants + validation | Invalid specs raise typed errors; hash stable; tests pass. |
| L2 | `domain/lab/score.py`: blocks, filters, groups, composite | MOM_6_1-only spec ranks exactly like `momentum_scores`; no-look-ahead test (changing data after T does not change T's scores); groups below `MIN_GROUP_SIZE` raise or merge as decided. |
| L3 | `scores` hook in `MomentumConfig` | v2-as-spec equity equals plain v2 equity on a fixture. |
| L4 | `domain/lab/gate.py` + `lab_validation.py` | DSR matches a worked example; gate table built from a fixture run. |
| L5 | Trial log + quarter budget | 51st counted trial in a quarter is refused; baseline not counted. |
| L6 | CLI `lab run`, `lab trials`, `lab baseline`; first real run of the baseline | Real baseline OOS numbers match the v2 Gate B numbers in PROGRESS.md (sanity). |
| L7 | `StrategyProposer` port, Gemini + Ollama adapters, `lab propose` | Recorded-response tests; bad JSON rejected; LLM down → clear message. |
| L8 | Markdown report per trial; docs: PROGRESS, ADR 0007 consequences | User has run one idea end to end. |

Planned guard experiments (user, 2026-12-14; step L9): a low-delivery pump filter, a
one-day-jump filter, breadth or rising-VIX as an extra weak-market signal, and ASM/GSM
exclusion (live only, not testable without history). First trial result: v2 + 20% trailing
stop failed (OOS CAGR 13.2% vs 17.2%).

Out of scope: dashboard pages, automatic promotion, paper-trading a candidate (needs its
own ADR), any change to momentum v2.

## Open points for the user (ask at L0)

1. **Sector groups.** We have no point-in-time sector history (see
   `domain/signals/rs_leader.py`): only today's sector from the fundamentals snapshot, and
   none for many delisted stocks. Options: (a) leave sector out of v1 (proposed),
   (b) use today's sector for all history and put delisted stocks in "unknown" (survivor
   bias risk, results would be flagged).
2. **Proposed limits:** `MAX_BUFFER_RANK = 40`, `MAX_BLOCKS = 4`, `MIN_DSR = 0.95`,
   `MIN_GROUP_SIZE = 50`. OK?
3. **News mood block.** FinBERT scoring of the 2016+ filings runs newest first and may be
   incomplete. Allow `NEWS_MOOD_30D` only once scoring covers the whole screening period
   (proposed: block refused by `lab run` until coverage ≥ 95% from 2016)?
4. **Baseline to beat:** plain momentum v2 (proposed), or also the Nifty 200 benchmark only?
