import { usePeers } from "../../shared/api/hooks";
import { Panel, QueryState } from "../../shared/ui/Panel";

const n = (x: number) => x.toFixed(1);

export function PeerPanel() {
  const q = usePeers();
  return (
    <Panel title="Against the sector (information only)">
      {q.data && q.data.stocks.length > 0 ? (
        <div className="space-y-3">
          {q.data.stocks.map((s) => (
            <div key={s.symbol}>
              <h4 className="text-sm font-semibold">
                {s.symbol} <span className="font-normal text-[var(--text-secondary)]">· {s.sector}</span>
              </h4>
              {s.contradiction && <p className="text-sm">{s.contradiction}</p>}
              <ul className="text-sm text-[var(--text-secondary)]">
                {s.metrics.map((m) => (
                  <li key={m.label}>
                    {m.label}: {n(m.value)} vs sector median {n(m.median)} ({m.peers} peers) ·{" "}
                    {m.better ? "as good or better" : "weaker"}
                  </li>
                ))}
              </ul>
            </div>
          ))}
          <p className="text-xs text-[var(--text-secondary)]">
            Sector median of the other stocks we hold fundamentals for. It does not change any pick.
          </p>
        </div>
      ) : (
        <QueryState
          isLoading={q.isLoading}
          error={q.error}
          empty="No sector comparison yet (needs a card and fundamentals for at least 3 sector peers)."
        />
      )}
    </Panel>
  );
}
