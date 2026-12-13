import { useAlerts } from "../../shared/api/hooks";
import { Panel, QueryState } from "../../shared/ui/Panel";

// Urgency shows as a text label plus colour, never colour alone.
const URGENCY: Record<string, { label: string; color: string }> = {
  urgent: { label: "URGENT", color: "var(--critical)" },
  important: { label: "Important", color: "var(--text-primary)" },
  info: { label: "Info", color: "var(--text-secondary)" },
};

export function AlertsPanel() {
  const { data, isLoading, error } = useAlerts();
  return (
    <Panel title="Alerts · last 30 days">
      {data && data.length > 0 ? (
        <table className="w-full text-sm">
          <tbody>
            {data.map((a, i) => {
              const u = URGENCY[a.urgency] ?? { label: a.urgency, color: "var(--text-secondary)" };
              return (
                <tr key={`${a.day}-${a.kind}-${a.symbol ?? ""}-${i}`} className="border-t border-[var(--grid)]">
                  <td className="py-1 pr-3 tabular-nums text-[var(--text-secondary)]">{a.day}</td>
                  <td className="py-1 pr-3 font-semibold" style={{ color: u.color }}>
                    {u.label}
                  </td>
                  <td className="py-1">{a.text}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <QueryState isLoading={isLoading} error={error} empty="No alerts. Quiet is normal: alerts come only when something changes." />
      )}
      <p className="mt-2 text-xs text-[var(--text-secondary)]">Alerts never place orders. Paper trading only.</p>
    </Panel>
  );
}
