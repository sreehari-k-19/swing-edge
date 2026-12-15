import { usePortfolioRisk } from "../../shared/api/hooks";
import { Panel, QueryState, Stat } from "../../shared/ui/Panel";

const pct = (x: number | null) => (x == null ? "–" : `${(x * 100).toFixed(1)}%`);
const num = (x: number | null) => (x == null ? "–" : x.toFixed(2));

export function RiskPanel() {
  const q = usePortfolioRisk();
  return (
    <Panel title="Risk of the holdings (information only)">
      {q.data ? (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-8">
            <Stat label="Beta vs Nifty 200" value={num(q.data.beta)} />
            <Stat label="Yearly swing (volatility)" value={pct(q.data.volatility)} />
            <Stat label="Bad day, 1 in 20 (VaR)" value={pct(q.data.var_95)} />
            <Stat label="Average of worse days (CVaR)" value={pct(q.data.cvar_95)} />
          </div>
          {q.data.pairs.length > 0 ? (
            <div>
              <h4 className="text-xs font-semibold text-[var(--text-secondary)]">Move almost together</h4>
              <ul className="list-disc pl-5 text-sm">
                {q.data.pairs.map((p) => (
                  <li key={`${p.first}-${p.second}`}>
                    {p.first} and {p.second}: {p.correlation.toFixed(2)}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="text-sm text-[var(--text-secondary)]">No pair of holdings moves almost together.</p>
          )}
          <p className="text-xs text-[var(--text-secondary)]">
            From the last year of daily prices at today's weights. It does not change any pick, size or stop.
          </p>
        </div>
      ) : (
        <QueryState isLoading={q.isLoading} error={q.error} empty="No holdings yet, so no risk numbers." />
      )}
    </Panel>
  );
}
