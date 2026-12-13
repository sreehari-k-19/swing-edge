import { useAiCard, useNewsStatus } from "../../shared/api/hooks";
import type { AiCard } from "../../shared/api/client";
import { Panel, QueryState } from "../../shared/ui/Panel";

// Verdict shows as a text label plus colour, never colour alone.
const VERDICT: Record<string, { label: string; color: string }> = {
  risk_flag: { label: "RISK FLAG", color: "var(--critical)" },
  caution: { label: "Caution", color: "var(--text-primary)" },
  confirm: { label: "Confirm", color: "var(--text-secondary)" },
};
const ORDER: Record<string, number> = { risk_flag: 0, caution: 1, confirm: 2 };

function Reasons({ reasons }: { reasons: AiCard["reasons"] }) {
  return (
    <ul className="space-y-1 text-sm">
      {reasons.map((r) => (
        <li key={r.symbol}>
          <strong>{r.symbol}</strong> <span className="text-[var(--text-secondary)]">{r.text}</span>
        </li>
      ))}
    </ul>
  );
}

function Checks({ checks }: { checks: AiCard["checks"] }) {
  if (checks.length === 0) {
    return <p className="text-sm text-[var(--text-secondary)]">AI news check not run for this card.</p>;
  }
  const sorted = [...checks].sort((a, b) => (ORDER[a.verdict] ?? 3) - (ORDER[b.verdict] ?? 3));
  return (
    <table className="w-full text-sm">
      <tbody>
        {sorted.map((c) => {
          const v = VERDICT[c.verdict] ?? { label: c.verdict, color: "var(--text-secondary)" };
          return (
            <tr key={c.symbol} className="border-t border-[var(--grid)] align-top">
              <td className="py-1 pr-3 font-semibold">{c.symbol}</td>
              <td className="py-1 pr-3 font-semibold" style={{ color: v.color }}>
                {v.label}
              </td>
              <td className="py-1">
                {c.summary}
                {c.red_flags.length > 0 && (
                  <span className="text-[var(--text-secondary)]"> · flags: {c.red_flags.join(", ")}</span>
                )}
                <span className="text-[var(--text-secondary)]">
                  {" "}
                  · {Math.round(c.confidence * 100)}% · {c.model}
                </span>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function AiPanel() {
  const card = useAiCard();
  const status = useNewsStatus();
  return (
    <Panel title="Why this card · AI news check">
      {card.data ? (
        <div className="space-y-4">
          <div>
            <h3 className="mb-1 text-sm font-semibold">Reasons (computed facts, {card.data.as_of})</h3>
            <Reasons reasons={card.data.reasons} />
          </div>
          <div>
            <h3 className="mb-1 text-sm font-semibold">AI news check (shadow mode: changes nothing)</h3>
            <Checks checks={card.data.checks} />
          </div>
        </div>
      ) : (
        <QueryState isLoading={card.isLoading} error={card.error} empty="No card yet: reasons appear with the first card." />
      )}
      {status.data && (
        <p className="mt-3 text-xs text-[var(--text-secondary)]">
          News data: {status.data.filings.toLocaleString("en-IN")} NSE filings, {status.data.scored.toLocaleString("en-IN")} with
          FinBERT sentiment, latest {status.data.latest ?? "none"}. AI text can be wrong. Paper trading only.
        </p>
      )}
    </Panel>
  );
}
