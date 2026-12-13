import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useEquity, useIndex } from "../../shared/api/hooks";
import { Panel, QueryState } from "../../shared/ui/Panel";
import { buildRows, type Row } from "./series";

const SERIES = [
  { key: "paper", name: "Paper portfolio", color: "var(--series-1)" },
  { key: "nifty", name: "Nifty 200", color: "var(--series-2)" },
] as const;

function EndLabel({ rows, keyName, name }: { rows: Row[]; keyName: "paper" | "nifty"; name: string }) {
  const last = rows.at(-1)?.[keyName];
  return (
    <span className="mr-4 text-sm">
      {name}: <strong className="tabular-nums">{last == null ? "-" : last.toFixed(1)}</strong>
    </span>
  );
}

export function PerformancePage() {
  const equity = useEquity();
  const start = equity.data?.[0]?.day;
  const index = useIndex("NIFTY 200", start);
  const [asTable, setAsTable] = useState(false);
  const rows = equity.data && index.data ? buildRows(equity.data, index.data) : [];

  return (
    <Panel title="Paper equity vs Nifty 200 (both start at 100)">
      {rows.length < 2 ? (
        <QueryState
          isLoading={equity.isLoading || index.isLoading}
          error={equity.error ?? index.error}
          empty="Not enough paper history yet: the daily job adds one point per day."
        />
      ) : (
        <>
          <div className="mb-2 flex items-center justify-between">
            <div>
              {SERIES.map((s) => (
                <EndLabel key={s.key} rows={rows} keyName={s.key} name={s.name} />
              ))}
            </div>
            <button
              type="button"
              className="rounded border border-[var(--grid)] px-2 py-1 text-sm"
              onClick={() => setAsTable((v) => !v)}
            >
              {asTable ? "Show chart" : "Show table"}
            </button>
          </div>
          {asTable ? (
            <table className="w-full text-sm tabular-nums">
              <thead className="text-left text-[var(--text-secondary)]">
                <tr>
                  <th>Day</th>
                  <th className="text-right">Paper</th>
                  <th className="text-right">Nifty 200</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.day} className="border-t border-[var(--grid)]">
                    <td>{r.day}</td>
                    <td className="text-right">{r.paper.toFixed(1)}</td>
                    <td className="text-right">{r.nifty == null ? "-" : r.nifty.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="h-80" role="img" aria-label="Line chart of paper equity and Nifty 200, rebased to 100">
              <ResponsiveContainer>
                <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
                  <CartesianGrid stroke="var(--grid)" vertical={false} />
                  <XAxis dataKey="day" stroke="var(--text-secondary)" tick={{ fontSize: 12 }} minTickGap={40} />
                  <YAxis stroke="var(--text-secondary)" tick={{ fontSize: 12 }} domain={["auto", "auto"]} width={48} />
                  <Tooltip
                    contentStyle={{ background: "var(--surface-1)", borderColor: "var(--grid)", color: "var(--text-primary)" }}
                    formatter={(value) => (typeof value === "number" ? value.toFixed(1) : String(value ?? "-"))}
                  />
                  <Legend />
                  {SERIES.map((s) => (
                    <Line
                      key={s.key}
                      dataKey={s.key}
                      name={s.name}
                      stroke={s.color}
                      strokeWidth={2}
                      dot={false}
                      activeDot={{ r: 4 }}
                      connectNulls
                      isAnimationActive={false}
                    />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </>
      )}
    </Panel>
  );
}
