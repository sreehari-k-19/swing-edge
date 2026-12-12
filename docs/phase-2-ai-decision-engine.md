# SwingEdge – AI Decision Engine Plan

> **Placement.** Phase 2 in the roadmap (`docs/BUILD_STEPS.md`): after Phase 1 (core system, Gate B passed) and Phase 1.5 (basic live alerts). It replaces BUILD_STEPS Phase 6 (AI layer) and the old "LightGBM ranker" line under "Later".
>
> **Open points to settle before building** (added by Claude, 2026-12-12):
> 1. **Time barrier: 10 days vs 7.** Labelling uses a 10-day time barrier; the spec's risk engine has a 7-day time stop. Labels must use the same exit rules as live trading, so one of the two has to change.
> 2. **No history for some features.** FII net flow and fundamentals have no point-in-time history (ADR 0003). They cannot be training features until enough of our own collected history exists (or an XBRL backfill is done). Likely v1 feature set: technical, relative strength, market (regime, VIX, breadth) and delivery %.
> 3. **Timing vs the spec.** The spec adds the ML ranker only after the rule system is profitable in paper trading. This plan builds it after Gate B. Building after Gate B is fine as long as it does not affect live suggestions before paper trading passes.
> 4. **Universe size.** "~200 stocks" here; the built universe is turnover-based (ADR 0003), likely a few hundred stocks.
> 5. **Source text truncated.** The note ends partway through section 9 ("Data collection that starts now"). The rest is still to be supplied.

## Instruction for the agent
Create this as a new plan file `docs/phase-2-ai-decision-engine.md`. Do not change Phase 1 risk formulas. Build in the order listed under "Build order". Every component must have unit tests and must be validated before it affects suggestions.

## Goal
Replace fixed-weight scoring with a learned decision engine that combines price history, fundamentals, market data and news. AI improves which trades are suggested and explains why. Entry, stop, target and quantity stay as fixed formulas.

## Prerequisites (from Phase 1)
- Clean, split-adjusted NSE daily data for 5+ years, including delisted stocks (bhavcopy archive)
- Regime gate, trend pullback screener, risk engine with unit tests
- Backtester with costs, slippage and next-day fills
- SQLite database and module layout: data, signals, risk, ai, journal, backtest
- Fixed-weight score working (becomes the baseline to beat)

## Decision pipeline
| Stage | Component | Output |
| --- | --- | --- |
| 1 | Rule screener | 20–30 candidates from ~200 stocks |
| 2 | Learned combiner (LightGBM) | Calibrated probability of hitting 2R before stop |
| 3 | EV ranking | Expected value per trade in R, after costs |
| 4 | Correlation filter | Removes candidates correlated > 0.7 with open trades |
| 5 | LLM analyst | confirm / lower / reject + evidence for and against |
| 6 | Risk engine (unchanged) | Entry, stop, target, quantity, caps |
| 7 | Trade explainer | Plain-language reason using SHAP drivers + facts |

## 1. Labelling: triple barrier
- For every historical setup since 2015 across the universe, label by the first barrier hit:
  - Upper: 2R target → 1 (win)
  - Lower: stop → 0 (loss)
  - Time: 10 trading days → 0 (no follow-through)
- Use the same entry, stop and fill rules as the live risk engine.
- Store labels with setup date, exit date and realised R.

## 2. Features (point-in-time only)
- **Technical:** distance from 20/50/200 DMA, RSI(14), ATR %, pullback depth, volume ratio vs 20-day average, 20/60-day return, range tightness, days since 52-week high
- **Relative strength:** 3-month return vs Nifty, sector index trend, stock rank within sector
- **Market:** regime, India VIX level and 5-day change, Nifty breadth (% stocks above 50 DMA), FII net flow 5-day sum
- **Fundamentals:** sales and profit growth (YoY, 4 quarters), ROE, debt to equity, promoter pledge – each quarter usable only 60 days after quarter end
- **Smart money:** delivery % vs 20-day average, bulk/block deal flag
- **Sentiment (added later):** 5-day FinBERT average, news count, LLM risk flag – only after 6–12 months of collected history
- Limit to 15–25 features. Every feature must use only data available at that day's close.

## 3. Learned combiner (meta-labelling)
- Model: LightGBM classifier, shallow trees, strong regularisation.
- Role: rules pick candidates; the model decides take or skip (meta-labelling).
- Trained on all historical setups, not just your trades.
- Retrained quarterly.

## 4. Validation
- **Purged, embargoed walk-forward:** remove training samples whose holding window overlaps the test block; 10-day embargo after each test block.
- **Baseline comparison:** combiner must beat fixed-weight scoring out-of-sample by at least +0.1R expectancy after costs.
- **Regime check:** report results for bull, sideways and bear periods separately.
- **Overfitting guard:** log every variant tested; if more than 20 variants, raise required out-of-sample expectancy from 0.3R to 0.4R.

## 5. Calibration and EV ranking
- Calibrate probabilities with isotonic regression on out-of-sample predictions; check with a reliability plot.
- EV (in R) = p × reward_R − (1 − p) × 1 − cost_R
- Rank candidates by EV; drop any with EV ≤ 0.

## 6. Correlation-aware selection
- Skip a candidate if its 60-day daily-return correlation with any open trade is above 0.7.
- Sector cap (max 2) still applies.

## 7. LLM analyst
- Model: Qwen3 (8B/14B) via Ollama; Gemini free tier as backup.
- Runs only on the top 10 after EV ranking.
- Input: setup facts, combiner probability, top SHAP drivers, last 4 quarters' key numbers, last 5 days' news with dates, upcoming events.
- Prompt: use only the given data; list evidence for, evidence against, red flags.
- Output (validated JSON):
```json
{"verdict": "confirm | lower | reject",
 "evidence_for": ["..."], "evidence_against": ["..."],
 "risk_flag": false, "confidence": 0.0, "reason": "max 3 lines"}
```
- Effect: confirm = keep rank; lower = move below all confirmed; reject = remove.
- Cannot be backtested; measured in paper trading (confirmed vs rejected trade results).
- If unavailable, pipeline continues without it and marks cards "analyst not run".

## 8. Explainability
- SHAP values for every prediction; top 3 drivers shown on the trade card.
- Trade explainer (LLM) writes the reason only from computed facts and SHAP drivers.

## 9. Data collection that starts now
| Data | Action |
| --- | --- |
| News + FinBERT scores | Collect and store daily from day one (no free history exists) |
| LLM analyst outputs | Store every verdict with the trade outcome |

> _Source text ends here. The rest of section 9 and the "Build order" section referenced above are still to be added._
