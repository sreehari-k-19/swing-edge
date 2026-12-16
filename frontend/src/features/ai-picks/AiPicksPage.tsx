import { useAiPicks, usePickScorecard } from "../../shared/api/hooks";
import type { AiPickList, PickScorecard } from "../../shared/api/client";
import { Panel, QueryState, Stat } from "../../shared/ui/Panel";
import { makePicks } from "../../shared/api/client";
import { MakeButton } from "./MakeButton";
import { AiPlanSection } from "./AiPlanSection";
import { AiSwingSection } from "./AiSwingSection";
import { LaneCompareSection } from "./LaneCompareSection";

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

type Pick = AiPickList["picks"][number];

function Advice({ advice }: { advice: Pick["advice"] }) {
  if (!advice) return null;
  return (
    <div className="rounded border border-[var(--grid)] p-2 text-sm">
      <h4 className="mb-1 text-xs font-semibold text-[var(--text-secondary)]">AI advice (your plan is unchanged)</h4>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt className="text-[var(--text-secondary)]">Timing</dt>
        <dd>
          <strong>{advice.timing === "wait" ? "Wait" : "Now"}</strong> {advice.timing_why && `- ${advice.timing_why}`}
        </dd>
        <dt className="text-[var(--text-secondary)]">Size</dt>
        <dd>
          <strong>{advice.size === "smaller" ? "Smaller" : "Normal"}</strong> {advice.size_why && `- ${advice.size_why}`}
        </dd>
        {advice.stop_idea && (
          <>
            <dt className="text-[var(--text-secondary)]">Stop idea</dt>
            <dd>{advice.stop_idea}</dd>
          </>
        )}
        {advice.hold_idea && (
          <>
            <dt className="text-[var(--text-secondary)]">Hold</dt>
            <dd>{advice.hold_idea}</dd>
          </>
        )}
      </dl>
    </div>
  );
}

function PickCards({ data }: { data: AiPickList }) {
  return (
    <>
      <p className="mb-3 text-sm text-[var(--text-secondary)]">
        Picked on {data.as_of} · market {data.regime ?? "unknown"} · model {data.model} · equal weight{" "}
        {Math.round(data.weight * 100)}% each · buy at the next open, then a fixed rule sells: stop 15% below, target 30% above, or after 3 weeks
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
              <Advice advice={p.advice} />
            </article>
          ))}
        </div>
      )}
    </>
  );
}

function Scorecard({ data }: { data: PickScorecard }) {
  if (data.periods.length === 0) {
    return <p className="text-sm text-[var(--text-secondary)]">No lists to score yet. The first result shows about three weeks after the first list.</p>;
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
            <th className="py-1 pr-3 font-normal">Stocks (buy → sold at or now)</th>
            <th className="py-1 pr-3 text-right font-normal">Return</th>
            <th className="py-1 font-normal">Status</th>
          </tr>
        </thead>
        <tbody>
          {data.periods.map((p) => (
            <tr key={p.as_of} className="border-t border-[var(--grid)]">
              <td className="py-1 pr-3 tabular-nums">{p.as_of}</td>
              <td className="py-1 pr-3">
                {p.stocks.length === 0
                  ? p.symbols.join(", ")
                  : p.stocks.map((x) => `${x.symbol} ${x.buy_price} → ${x.sell_price}${x.held ? "" : ` (${x.exit_reason})`}`).join(", ")}
              </td>
              <td className="py-1 pr-3 text-right tabular-nums">{pct(p.ret)}</td>
              <td className="py-1 text-[var(--text-secondary)]">{p.is_open ? "some still held" : `all sold by ${p.exit_day}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {data.advice.length > 0 && (
        <div>
          <h3 className="mb-1 text-sm font-semibold">How the AI's advice turned out (before costs)</h3>
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-[var(--text-secondary)]">
                <th className="py-1 pr-3 font-normal">Advice</th>
                <th className="py-1 pr-3 text-right font-normal">Stocks</th>
                <th className="py-1 pr-3 text-right font-normal">Average</th>
                <th className="py-1 text-right font-normal">Worst</th>
              </tr>
            </thead>
            <tbody>
              {data.advice.map((g) => (
                <tr key={g.label} className="border-t border-[var(--grid)]">
                  <td className="py-1 pr-3">{g.label}</td>
                  <td className="py-1 pr-3 text-right tabular-nums">{g.count}</td>
                  <td className="py-1 pr-3 text-right tabular-nums">{pct(g.mean_return)}</td>
                  <td className="py-1 text-right tabular-nums">{pct(g.worst_return)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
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
        <div className="mb-3">
          <MakeButton
            label="Make AI picks now"
            run={makePicks}
            note="Asks the AI on the latest loaded close. Paper only, untested. Press Run check first for fresh data."
          />
        </div>
        {picks.data ? (
          <PickCards data={picks.data} />
        ) : (
          <QueryState
            isLoading={picks.isLoading}
            error={picks.error}
            empty="No AI pick list yet. Press Make AI picks now."
          />
        )}
      </Panel>
      <Panel title="Scorecard (paper)">
        {card.data ? <Scorecard data={card.data} /> : <QueryState isLoading={card.isLoading} error={card.error} empty="No data." />}
      </Panel>
      <AiPlanSection />
      <AiSwingSection />
      <LaneCompareSection />
    </div>
  );
}
