# ADR 0016: AI plan hold of 2-3 weeks and a formula profit target

Status: Accepted (user, 2026-12-16: "2 to max 3 weeks only, no need 3 months"; "for every trade we need to set a profit target"; scope "AI lanes and v2 momentum"; target "formula: 2R above the buy")

## Context

The AI full plan (ADR 0009 C) and the AI swing lane (ADR 0014) let the AI set a hold of 1 to 3 months and never gave a price target. The user wants shorter holds and a profit target on every trade.

CLAUDE.md section 5 says the AI never sets a price target. The user keeps that rule: the target is not the AI's choice. It follows by formula from the stop the AI already chooses.

## Decision

**1. Hold: 2 to 3 weeks** for the AI full plan and the AI swing lane (they share one plan model, so one limit). The hold is whole weeks. It ends at the open of the first trading day on or after the fill date plus the weeks. The AI full plan lane is now date based too (it used to sell at the next plan).

**2. Profit target by formula, AI lanes only.** `target = fill + 2 x (fill - stop)`, rounded down to the 5-paise tick (`PROFIT_TARGET_R = 2` in `domain/ai/plan.py`). The AI sets only the stop (10-25%), as before, so a 15% stop gives a target of about +30%.
- Simulated lanes: a close at or above the target sells at the next open (a gap fills at that open), the same timing as the stop.
- Live paper watch (ADR 0015): the live price at or above the target sells at the live price.
- v3 keeps its own goal (ADR 0011).

**3. v2 momentum: research only.** v2 has no stop, so "2R" is undefined for it. The lab (ADR 0007) and the momentum backtest get a `target_pct` rule (10-80% above the buy, research only, not offered to the AI proposer). v2 stays as it is until a variant passes the lab gate (walk-forward out of sample and the +/-20% stability test) and the user approves. Results are in `docs/PROGRESS.md`.

**4. Storage.** Plan lines save `hold_weeks`; a plan saved before this ADR (months) is read with the hold capped at 3 weeks and a warning in the log. `live_paper_fills` gets `hold_weeks` (renamed from `hold_months`) and `target_price`, migration `b3e6a1c80d47`.

## Consequences

- CLAUDE.md section 5 is amended: the AI still never sets a target; the target is a formula from the stop.
- Shorter holds mean more trades and more costs. Earlier evidence is against tight exits (swing setups failed Gate B; v2 with a 20% trailing stop failed the lab). The AI lanes stay untested and paper only; judge them after about 3 months.
- A target caps winners. The lab test on v2 exists to measure that cost before v2 is touched.
- No look-ahead: the target uses closes known at the end of a day and fills at the next open.

## Amendment 2026-12-16: all lanes

The user asked for a 2-3 week hold and a 2R target on every lane.

- **v3 chance (ADR 0011):** goal fixed at 2R (was 1-5R); time stop 10-15 trading days (was 3-60). Still research only.
- **AI picks (ADR 0008):** the AI still picks only the stocks. Code now applies a fixed rule to each pick: stop 15% below the buy (`PICK_EXIT.stop_pct`), target at +2 x the stop distance (+30%), sell at the first open on or after 3 weeks, always at the open after the trigger close. The AI sets none of these. The v2 veto shadow (ADR 0013) keeps its old "held to the next list" scoring.
- **v2 momentum and the live v2 card:** unchanged. Research only until a lab variant passes the gate and the user approves. Lab results, all FAIL against v2 at 17.6% OOS: +30% target 15.2%; +50% target 13.8%; 15% stop + 30% target 8.8% (max drawdown 21%); 20% stop + 40% target 11.2% (24.5%). v2 stays without a target.
- **v2 rebalance every 10 / 15 trading days (research):** 14.3% FAIL / 19.8% FAIL (passes every check except the deflated Sharpe, 0.863 vs 0.95); 15 days with the 15% stop and 30% target: 10.4% FAIL. v2 stays monthly.
