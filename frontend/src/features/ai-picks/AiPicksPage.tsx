import { useAiPicks, usePickScorecard } from "../../shared/api/hooks";
import type { AiPickList, PickScorecard } from "../../shared/api/client";
import { Panel, QueryState, Stat } from "../../shared/ui/Panel";

const pct = (x: number) => `${x >= 0 ? "+" : ""}${(x * 100).toFixed(1)}%`;

function Meter({ value }: { value: number }) {
  const width = Math.round(Math.max(0, Math.min(1, value)) * 100);
  return (
    <div className="flex items-center gap-2 text-sm">
      <div
        role="meter"
        aria-label="Conviction"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={width}
        className="h-2 w-32 rounded bg-[var(--grid)]"
      >
        <div className="h-2 rounded bg-[var(--series-1)]" style={{ width: `${width}%` }} />
      </div>
      <span className="tabular-nums">Conviction {width}%</span>
    </div>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h4 className="text-xs font-semibold text-[var(--text-secondary)]">{title}</h4>
      <ul className="list-disc pl-5 text-sm">
        {items.map((i) => (
          <li key={i}>{i}</li>
        ))}
      </ul>
    </div>
  );
}

function PickCards({ data }: { data: AiPickList }) {
  return (
    <>
      <p className="mb-3 text-sm text-[var(--text-secondary)]">
        Picked on {data.as_of} · market {data.regime ?? "unknown"} · model {data.model} · equal weight{" "}
        {Math.round(data.weight * 100)}% each · buy at the next open, hold to the next list
      </p>
      {data.picks.length === 0 ? (
        <p className="text-sm">The model picked nothing this time.</p>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {data.picks.map((p) => (
            <article key={p.symbol} className="space-y-2 rounded-lg border border-[var(--grid)] p-3">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-lg font-bold">{p.symbol}</h3>
                <Meter value={p.conviction} />
              </div>
              <p className="text-sm">{p.summary}</p>
              <List title="Why" items={p.reasons_for} />
              <List title="Watch out" items={p.reasons_against} />
              <List title="Risks" items={p.risks} />
            </article>
          ))}
        </div>
      )}
    </>
  );
}

function Scorecard({ data }: { data: PickScorecard }) {
  if (data.periods.length === 0) {
    return <p className="text-sm text-[var(--text-secondary)]">No lists to score yet. The first result shows a month after the first list.</p>;
  }
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-8">
        <Stat label="AI picks, total (after costs)" value={data.ai_total == null ? "–" : pct(data.ai_total)} />
        <Stat label="Nifty 200, same period" value={data.benchmark_total == null ? "–" : pct(data.benchmark_total)} />
      </div>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[var(--text-secondary)]">
            <th className="py-1 pr-3 font-normal">List of</th>
            <th className="py-1 pr-3 font-normal">Stocks</th>
            <th className="py-1 pr-3 text-right font-normal">Return</th>
            <th className="py-1 font-normal">Status</th>
          </tr>
        </thead>
        <tbody>
          {data.periods.map((p) => (
            <tr key={p.as_of} className="border-t border-[var(--grid)]">
              <td className="py-1 pr-3 tabular-nums">{p.as_of}</td>
              <td className="py-1 pr-3">{p.symbols.join(", ")}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{pct(p.ret)}</td>
              <td className="py-1 text-[var(--text-secondary)]">{p.is_open ? "held now" : `sold ${p.exit_day}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function AiPicksPage() {
  const picks = useAiPicks();
  const card = usePickScorecard();
  return (
    <div className="space-y-4">
      <div role="note" className="rounded-lg border-2 border-[var(--text-primary)] p-3 text-sm">
        <strong>Untested AI suggestions.</strong> Check every pick yourself before any order. These are not tested on
        history; the scorecard below tracks them on paper. AI text can be wrong.
      </div>
      <Panel title="This month's AI picks">
        {picks.data ? (
          <PickCards data={picks.data} />
        ) : (
          <QueryState
            isLoading={picks.isLoading}
            error={picks.error}
            empty="No AI pick list yet. It arrives at the month-end, or run: swing-edge ai picks --make"
          />
        )}
      </Panel>
      <Panel title="Scorecard (paper)">
        {card.data ? <Scorecard data={card.data} /> : <QueryState isLoading={card.isLoading} error={card.error} empty="No data." />}
      </Panel>
    </div>
  );
}
