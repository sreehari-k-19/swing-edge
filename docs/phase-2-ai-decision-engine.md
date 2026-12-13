# Swing Edge – Phase 2 Plan: AI Decision Engine (v2 momentum)

Status: **approved by the user 2026-12-13** (all 4 open points: yes). Decisions in ADR 0006.
Rewritten for strategy v2 (monthly momentum, ADR 0005). The earlier swing-trade version (2R labels, stops, 10-day barrier) is in git history; it no longer applies, because the swing setups failed Gate B.

## Goal
Use AI to improve **which** stocks the monthly card buys, and to explain each card in plain words. Quantity, prices and the rebalance rules stay fixed formulas.

## Ground rules (from CLAUDE.md, never broken)
- The AI never sets entry price, quantity or position size. It can only re-order candidates or attach a flag.
- Nothing AI-made affects the paper or real card until it passes its own gate **and** the user approves.
- The system runs normally when any AI part is down: the card says "AI not run".
- Point-in-time only: a feature or headline on day T must have been known by T's close.
- LLM output is JSON, validated by Pydantic; invalid output is discarded and logged, never guessed.

## Where each model runs (user decision, 2026-12-13)

| Job | Where | Model | Why |
|---|---|---|---|
| Re-rank momentum candidates | Local (CPU) | LightGBM | Small, fast, trained on our own backtest data |
| News sentiment score | Local (M4 GPU via PyTorch) | FinBERT (`ProsusAI/finbert`, ~0.4 GB) | Finance-tuned, free, no data leaves the Mac |
| News check on the month's buys | Cloud | Gemini free tier, a Flash model (name in config) | ~20–40 calls a month, well inside free limits; better reasoning than a local 8B |
| Fallback | — | none | Card marked "AI check not run"; a local Ollama model can be added later if needed |

**Gemini free tier, handled carefully:** Google may use free-tier inputs to improve its products, so prompts carry only public facts (symbol, sector, momentum rank, dated headlines, event dates). Never capital, quantities, account or personal details. Every call is cached by a hash of its prompt (never paid for twice), retried with backoff, and logged.

## Pipeline at each month-end

| Stage | Component | Output | Affects the card? |
|---|---|---|---|
| 1 | Momentum ranking (built) | Top 40 candidates | Yes (today's rule) |
| 2 | LightGBM re-ranker | Expected next-month excess return per candidate | Only after Gate AI-1 + user approval |
| 3 | Rebalance rules (built) | Top 20, buffer 30, weak-market rule | Yes (unchanged) |
| 4 | Gemini news check on the buys | confirm / caution / risk flag + evidence | No: **shadow mode** until Gate AI-2 |
| 5 | Card explainer | Plain reason per buy and sell | Text only |

## 1. News data (start first: no free history exists)
- **Sources:**
  - NSE corporate announcements (public JSON, no cookies). Verified: history back to 2016 with exact times, so it can be **backfilled**.
  - ~~Google News RSS~~: **not used**. Its feed terms allow only a personal feed reader (ADR 0006).
  - Polite fetching: cache raw files, never fetch the same day twice, rate-limit.
- **Stored per headline:** symbol, published time (UTC), source, title, link, `known_from` (date it was first seen).
- **Coverage:** universe stocks plus current holdings, daily, as a step in `swing-edge daily`.

## 2. FinBERT sentiment
- Score each new headline: positive / neutral / negative + confidence. Store with the headline.
- Daily per-stock summary: 5-day average sentiment, headline count.
- **Not a ranking feature yet:** only after 6–12 months of our own collected history, and then only through the Gate AI-1 process.

## 3. LightGBM re-ranker
**Samples:** at every month-end since 2016, each stock in the momentum top 40.

**Label:** the stock's return from the next day's open to the following month's fill, minus the median return of the top 40. This is the same fill timing as the card, so the label matches what the card would really earn.

**Features** (point-in-time, about 15; no fundamentals or FII, which have no history per ADR 0003):

| Group | Features |
|---|---|
| Momentum | 6-1 score, 12-1 score, 3-month return, rank change vs last month |
| Trend | distance from 50 and 200 DMA, distance from 52-week high |
| Risk | 60-day volatility, 6-month max drawdown, beta to Nifty |
| Liquidity | 20-day turnover, delivery % vs 60-day average |
| Market | regime, India VIX, breadth (% of universe above its 200 DMA) |

**Model:** LightGBM regressor, shallow trees (depth 3–4), strong regularisation, fixed seed. Explanations use LightGBM's built-in SHAP values (`pred_contrib`), so no extra library.

**Use:** inside the top 40, order by the model's prediction instead of the raw momentum score. The top-20 hold and buffer-30 rules stay as they are.

## 4. Gate AI-1: does the re-ranker beat plain momentum?
- **Purged walk-forward:** train on 3 years, test the next year, rolling yearly (the same windows as the momentum walk-forward). Drop training months whose label window overlaps the test year, plus a 1-month embargo.
- **Pass needs all of:**
  - excess CAGR over **plain momentum** ≥ +2% a year, out-of-sample, after costs
  - Sharpe not lower than plain momentum's
  - Monte Carlo 95% drawdown no more than 3 points worse than plain momentum's
  - stable at ±20% on depth, learning rate and number of trees
  - better than plain momentum in at least 5 of 8 test years
- **Overfitting guard:** every variant is logged. Above 20 variants, the excess bar rises to +3% a year.
- **If it fails:** plain momentum stays. That is a fine result, and no tuning is done just to pass.
- **Retrain:** yearly, with the same walk-forward check before the new model is used.

## 5. Gemini news check (shadow mode first)
- **Runs on:** the card's buys only (about 5–15 a month), after the card is made.
- **Input:** symbol, company name, sector, momentum rank, the last 30 days of dated headlines with their FinBERT scores, events in the next 30 days. Nothing else.
- **Prompt rules:** use only the given data; list evidence for and against; name red flags (fraud or governance, regulator action, pledge, results shock, one-off spike such as a takeover offer).
- **Output (Pydantic-validated JSON):**
```json
{"verdict": "confirm | caution | risk_flag",
 "red_flags": ["governance | regulatory | pledge | results | one_off_spike | other"],
 "evidence_for": ["..."], "evidence_against": ["..."],
 "confidence": 0.0, "summary": "max 3 lines"}
```
- **Effect in v1:** none. The verdict is stored and shown on the card and in Telegram, so you can read it, but the card's buys do not change.

## 6. Gate AI-2: should risk flags skip buys?
- After at least 6 months of paper trading and at least 20 `risk_flag` verdicts: compare the next-month return of flagged buys with unflagged buys.
- If flagged buys did clearly worse, propose the rule "a `risk_flag` buy is skipped and the next-ranked stock is bought instead". The user decides. Until then, it stays shadow-only.

## 7. Card explainer
- **Template first:** each line on the card gets a short reason built from computed facts, for example "Bought: momentum rank 4 (6-1 return +38%); top drivers: near 52-week high, low volatility." Deterministic, so it cannot make up facts.
- When the re-ranker is in use, its top 3 SHAP drivers are added.
- The Gemini summary (from section 5) is shown beside the template, labelled as AI text.

## 8. Code layout (hexagonal rules unchanged)

| Layer | New code |
|---|---|
| `domain/ai/` | feature and label builders (pandas), verdict dataclass, Gate AI-1 and AI-2 checks, template explainer |
| `application/ports/` | `NewsSource`, `SentimentScorer`, `Ranker`, `NewsAnalyst` Protocols |
| `application/use_cases/` | collect news, score sentiment, train and evaluate the ranker, run the news check |
| `infrastructure/` | NSE announcements and RSS clients, FinBERT scorer, LightGBM ranker, Gemini client with Pydantic schema |
| `entrypoints/` | `daily` steps (news, sentiment), `ai` CLI commands, `/ai/...` API, card panel |

## 9. New dependencies (need approval + ADR 0006)

| Library | Why | Note |
|---|---|---|
| `lightgbm` | the re-ranker | small |
| `torch`, `transformers` | FinBERT | large (about 1–2 GB installed) |
| `google-genai` | Gemini client | small |

All go in an **optional `ai` dependency group**, so `make setup` and `make check` stay light and the core system never needs them. AI tests use fakes, and a separate `make check-ai` covers the real libraries.
New settings in `.env.example`: `SWING_GEMINI_API_KEY`, `SWING_GEMINI_MODEL`.

## 10. Build order
1. ✅ **ADR 0006.** Dependency group added at the step that first needs each library.
2. ✅ **News collector** (2026-12-13): `news` table, NSE announcements source, `news` step in `daily` (last), `data news --start 2016-01-01` backfill.
3. ✅ **FinBERT scoring** (2026-12-13): `ai sentiment` command, `sentiment` step in `daily` (not run without the `ai` group), about 400 filings a second on the M4 GPU.
4. ✅ **Dataset builder** (2026-12-13): `domain/ai/dataset.py` (14 features, label = next-fill-to-next-fill return minus the top-40 median), `ai dataset` command. Real run: 5,240 rows, 131 month-ends (2016-01 → 2026-11), 44 s.
5. ✅ **LightGBM re-ranker + purged walk-forward + Gate AI-1 report** (code 2026-12-13; `ai rerank-gate`). **Gate AI-1 FAILED** (2026-12-13): OOS 2019–2026 CAGR 17.2% vs 17.2%, Sharpe 0.99 vs 0.91, max DD 19.7% vs 34.5%, better in 4 of 8 years, 3 of 7 ±20% variants lose. Not used; plain momentum stays. 7 variants logged.
6. ✅ **News check in shadow mode** (2026-12-13): Gemini first, Ollama (`qwen3:8b`, local) as backup, order in `SWING_LLM_ORDER`; strict Pydantic JSON; cached by prompt hash in `news_checks`; `news_check` step on card days (Telegram text says it changes nothing); `ai check-card` command.
7. ✅ **Template explainer** (2026-12-13): `domain/ai/explainer.py`, `card_reasons` step after `rebalance`, reasons in `paper card`. Facts: rank of N, 6-1 return, distance from the 52-week high, volatility, filings and FinBERT mood (30 days), next known event. No SHAP (re-ranker not used).
8. ✅ **Dashboard and API** (2026-12-13): `/ai/card` (reasons + verdicts), `/ai/news/status`; "Why this card · AI news check" panel on the Today page (verdict label + colour, shadow-mode note, news-data line). Ranker status: not used (Gate AI-1 failed), stated in the docs.
9. **Gate AI-2 report**: after 6 months of verdicts.

## Open points (answered 2026-12-13)
1. News sources: yes. Verified: NSE announcements used; Google News RSS dropped for its terms (ADR 0006).
2. Gate AI-1 bar (+2% a year, 5 of 8 years): yes.
3. Shadow mode for the Gemini check, at least 6 months: yes.
4. Optional `ai` dependency group: yes.
