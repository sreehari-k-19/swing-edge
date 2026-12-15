import { useLaneCompare } from "../../shared/api/hooks";
import type { LaneCompare } from "../../shared/api/client";
import { Panel, QueryState } from "../../shared/ui/Panel";

const pct = (x: number | null) => (x == null ? "–" : `${x >= 0 ? "+" : ""}${(x * 100).toFixed(1)}%`);
const dd = (x: number | null) => (x == null ? "–" : `${(x * 100).toFixed(1)}%`);

function LaneTable({ data }: { data: LaneCompare }) {
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="text-left text-[var(--text-secondary)]">
          <th className="py-1 pr-3 font-normal">Lane</th>
          <th className="py-1 pr-3 text-right font-normal">Return</th>
          <th className="py-1 pr-3 text-right font-normal">Nifty 200</th>
          <th className="py-1 pr-3 text-right font-normal">Worst fall</th>
          <th className="py-1 pr-3 text-right font-normal">Trades</th>
          <th className="py-1 pr-3 text-right font-normal">Win rate</th>
          <th className="py-1 pr-3 text-right font-normal">Days</th>
          <th className="py-1 font-normal">Note</th>
        </tr>
      </thead>
      <tbody>
        {data.lanes.map((l) => (
          <tr key={l.name} className="border-t border-[var(--grid)]">
            <td className="py-1 pr-3 font-semibold">{l.name}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{pct(l.total)}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{pct(l.benchmark_total)}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{dd(l.max_drawdown)}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{l.has_data ? l.trades : "–"}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{l.win_rate == null ? "–" : `${Math.round(l.win_rate * 100)}%`}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{l.days}</td>
            <td className="py-1 text-[var(--text-secondary)]">
              {!l.has_data ? "nothing yet" : l.too_early ? "too early" : ""}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function LaneCompareSection() {
  const lanes = useLaneCompare();
  return (
    <Panel title="Lanes side by side (paper, after costs)">
      <div className="space-y-2">
        {lanes.data ? (
          <LaneTable data={lanes.data} />
        ) : (
          <QueryState isLoading={lanes.isLoading} error={lanes.error} empty="No lane data." />
        )}
        <p className="text-xs text-[var(--text-secondary)]">
          Every lane is measured the same way. "Too early" means under about 3 months: do not read a verdict into it.
          The AI lanes count only from their first saved list, because the model already knows the past.
        </p>
      </div>
    </Panel>
  );
}
