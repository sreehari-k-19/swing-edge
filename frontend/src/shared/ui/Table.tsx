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

const TAG_STYLE = {
  // Buy / Sell are actions, not good or bad: neutral. Win / Loss use the status colours.
  buy: "text-[var(--series-1)] ring-[var(--series-1)]",
  sell: "text-[var(--text-secondary)] ring-[var(--text-secondary)]",
  win: "text-[var(--good)] ring-[var(--good)]",
  loss: "text-[var(--critical)] ring-[var(--critical)]",
};

/** Buy / Sell / Win / Loss tag: always a word, colour only adds to it. */
export function Tag({ kind }: { kind: "buy" | "sell" | "win" | "loss" }) {
  const label = { buy: "Buy", sell: "Sell", win: "Win", loss: "Loss" }[kind];
  return <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ring-1 ${TAG_STYLE[kind]}`}>{label}</span>;
}
