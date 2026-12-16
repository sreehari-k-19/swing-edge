import { useAiPlan, usePlanScorecard } from "../../shared/api/hooks";
import type { AiPlan, PlanScorecard } from "../../shared/api/client";
import { makePlan } from "../../shared/api/client";
import { Panel, QueryState, Stat } from "../../shared/ui/Panel";
import { MakeButton } from "./MakeButton";

const pct = (x: number) => `${x >= 0 ? "+" : ""}${(x * 100).toFixed(1)}%`;
const share = (x: number) => `${Math.round(x * 100)}%`;
const REASON: Record<string, string> = { hold: "hold ended", stop: "stop hit", target: "target hit", open: "held now" };

export function PlanTable({ data }: { data: AiPlan }) {
  return (
    <div className="space-y-2">
      <p className="text-sm text-[var(--text-secondary)]">
        Plan of {data.as_of} · market {data.regime ?? "unknown"} · model {data.model} · cash {share(data.cash)}. Stop
        prices are set by formula from the actual fill.
      </p>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[var(--text-secondary)]">
            <th className="py-1 pr-3 font-normal">Stock</th>
            <th className="py-1 pr-3 font-normal">Entry</th>
            <th className="py-1 pr-3 text-right font-normal">Weight</th>
            <th className="py-1 pr-3 text-right font-normal">Stop below buy</th>
            <th className="py-1 pr-3 text-right font-normal">Hold</th>
            <th className="py-1 font-normal">Why</th>
          </tr>
        </thead>
        <tbody>
          {data.lines.map((l) => (
            <tr key={l.symbol} className="border-t border-[var(--grid)] align-top">
              <td className="py-1 pr-3 font-semibold">{l.symbol}</td>
              <td className="py-1 pr-3">{l.entry === "skip" ? "Skip" : "Next open"}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{l.entry === "skip" ? "–" : share(l.weight)}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{l.stop_pct == null ? "–" : share(l.stop_pct)}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{l.hold_weeks == null ? "–" : `${l.hold_weeks} wk`}</td>
              <td className="py-1">{l.why}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function PlanScore({ data, label = "AI full plan, total (after costs)" }: { data: PlanScorecard; label?: string }) {
  if (data.trades.length === 0) {
    return <p className="text-sm text-[var(--text-secondary)]">No plan trades to score yet.</p>;
  }
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-8">
        <Stat label={label} value={data.total == null ? "–" : pct(data.total)} />
        <Stat label="Nifty 200, same period" value={data.benchmark_total == null ? "–" : pct(data.benchmark_total)} />
        <Stat label="Stop-outs" value={String(data.stopped)} />
        <Stat label="Targets hit" value={String(data.target_hits)} />
      </div>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[var(--text-secondary)]">
            <th className="py-1 pr-3 font-normal">Stock</th>
            <th className="py-1 pr-3 font-normal">Bought</th>
            <th className="py-1 pr-3 text-right font-normal">Buy price</th>
            <th className="py-1 pr-3 text-right font-normal">Target</th>
            <th className="py-1 pr-3 text-right font-normal">Stop</th>
            <th className="py-1 pr-3 font-normal">Ended</th>
            <th className="py-1 pr-3 text-right font-normal">Sold at / now</th>
            <th className="py-1 text-right font-normal">Return</th>
          </tr>
        </thead>
        <tbody>
          {data.trades.map((t) => (
            <tr key={`${t.symbol}-${t.entry_day}`} className="border-t border-[var(--grid)]">
              <td className="py-1 pr-3">
                {t.symbol} <span className="text-[var(--text-secondary)]">({share(t.weight)})</span>
              </td>
              <td className="py-1 pr-3 tabular-nums">{t.entry_day}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{t.entry_price}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{t.target_price ?? "–"}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{t.stop_price ?? "–"}</td>
              <td className="py-1 pr-3">
                {REASON[t.reason] ?? t.reason} <span className="tabular-nums text-[var(--text-secondary)]">{t.exit_day}</span>
              </td>
              <td className="py-1 pr-3 text-right tabular-nums">{t.exit_price}</td>
              <td className="py-1 text-right tabular-nums">{pct(t.ret)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function AiPlanSection() {
  const plan = useAiPlan();
  const card = usePlanScorecard();
  return (
    <Panel title="AI full plan (untested): the AI also sets weight, stop and hold, within fixed limits">
      <div className="space-y-4">
        <MakeButton
          label="Make AI plan now"
          run={makePlan}
          note="Asks the AI on the latest loaded close. Paper only, untested. Press Run check first for fresh data."
        />
        {plan.data ? (
          <PlanTable data={plan.data} />
        ) : (
          <QueryState isLoading={plan.isLoading} error={plan.error} empty="No AI full plan yet. Press Make AI plan now." />
        )}
        <div>
          <h3 className="mb-1 text-sm font-semibold">Scorecard (paper)</h3>
          {card.data ? <PlanScore data={card.data} /> : <QueryState isLoading={card.isLoading} error={card.error} empty="No data." />}
        </div>
        <p className="text-xs text-[var(--text-secondary)]">
          Limits: weight 5–30% each (total at most 100%), stop 10–25% below the buy price, hold 2–3 weeks, a profit target at 2× the stop distance above the buy (by formula, never the AI's), entry next
          open or skip. Not tested on history. Check every line yourself.
        </p>
      </div>
    </Panel>
  );
}
