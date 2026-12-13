import { useHealth } from "../../shared/api/hooks";
import { Panel, QueryState } from "../../shared/ui/Panel";

// Status is shown as text plus colour, never colour alone.
const STATUS: Record<string, { label: string; color: string }> = {
  ok: { label: "OK", color: "var(--good)" },
  skipped: { label: "skipped", color: "var(--text-secondary)" },
  blocked: { label: "BLOCKED", color: "var(--critical)" },
  failed: { label: "FAILED", color: "var(--critical)" },
};

export function HealthPage() {
  const { data, isLoading, error } = useHealth();
  if (!data) {
    return (
      <Panel title="System health">
        <QueryState isLoading={isLoading} error={error} empty="No data." />
      </Panel>
    );
  }
  return (
    <Panel title={`System health · latest data ${data.latest_data ?? "none"}`}>
      {data.jobs.length === 0 ? (
        <p className="text-sm text-[var(--text-secondary)]">No job runs yet: run swing-edge daily.</p>
      ) : (
        <table className="w-full text-sm">
          <tbody>
            {data.jobs.map((j) => {
              const s = STATUS[j.status] ?? { label: j.status, color: "var(--text-secondary)" };
              return (
                <tr key={`${j.name}-${j.started_at}`} className="border-t border-[var(--grid)]">
                  <td className="py-1 tabular-nums text-[var(--text-secondary)]">{j.started_at.slice(0, 19)}</td>
                  <td className="py-1">{j.name}</td>
                  <td className="py-1 font-semibold" style={{ color: s.color }}>
                    {s.label}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
