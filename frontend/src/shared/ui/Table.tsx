import type { ReactNode } from "react";

/** A plain data table: scrolls sideways on small screens, numbers right-aligned. */
export function Table({ head, children }: { head: { label: string; right?: boolean }[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm tabular-nums">
        <thead className="text-left text-[var(--text-secondary)]">
          <tr>
            {head.map((h) => (
              <th key={h.label} className={`whitespace-nowrap px-2 py-1 font-normal ${h.right ? "text-right" : ""}`}>
                {h.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Td({ children, right, className = "" }: { children: ReactNode; right?: boolean; className?: string }) {
  return <td className={`whitespace-nowrap px-2 py-1 ${right ? "text-right" : ""} ${className}`}>{children}</td>;
}

/** Buy / Sell / Win / Loss tag: text plus colour, never colour alone. */
export function Tag({ kind }: { kind: "buy" | "sell" | "win" | "loss" }) {
  const good = kind === "buy" || kind === "win";
  const label = { buy: "Buy", sell: "Sell", win: "Win", loss: "Loss" }[kind];
  return (
    <span
      className={`rounded px-1.5 py-0.5 text-xs font-semibold ${
        good ? "text-[var(--good)] ring-1 ring-[var(--good)]" : "text-[var(--critical)] ring-1 ring-[var(--critical)]"
      }`}
    >
      {label}
    </span>
  );
}
