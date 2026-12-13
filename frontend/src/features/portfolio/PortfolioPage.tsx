import { usePaperStatus } from "../../shared/api/hooks";
import { pct, rupees } from "../../shared/lib/format";
import { Panel, QueryState, Stat } from "../../shared/ui/Panel";

export function PortfolioPage() {
  const { data, isLoading, error } = usePaperStatus();
  if (!data) {
    return (
      <Panel title="Paper portfolio">
        <QueryState isLoading={isLoading} error={error} empty="No paper account yet: run swing-edge paper init." />
      </Panel>
    );
  }
  return (
    <div className="space-y-4">
      <Panel title={`Paper portfolio · ${data.as_of}`}>
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <Stat label="Equity" value={rupees(data.equity)} />
          <Stat label="Return" value={pct(data.return_pct)} />
          <Stat label="Cash" value={rupees(data.cash)} />
          <Stat label="Positions" value={String(data.positions.length)} />
        </div>
      </Panel>
      <Panel title="Holdings">
        <table className="w-full text-sm tabular-nums">
          <thead className="text-left text-[var(--text-secondary)]">
            <tr>
              <th className="py-1">Symbol</th>
              <th className="py-1 text-right">Quantity</th>
              <th className="py-1 text-right">Last close</th>
              <th className="py-1 text-right">Value</th>
            </tr>
          </thead>
          <tbody>
            {data.positions.map((p) => (
              <tr key={p.symbol} className="border-t border-[var(--grid)]">
                <td className="py-1">{p.symbol}</td>
                <td className="py-1 text-right">{p.quantity}</td>
                <td className="py-1 text-right">₹{Number(p.last_close).toFixed(2)}</td>
                <td className="py-1 text-right">{rupees(Number(p.last_close) * p.quantity)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
