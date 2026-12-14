import type { ReactNode } from "react";

export function Panel({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <section className="rounded-xl border border-[var(--grid)] bg-[var(--surface-1)] p-5 shadow-sm">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-[var(--text-secondary)]">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Stat({ label, value, note, valueClass = "" }: { label: string; value: string; note?: string; valueClass?: string }) {
  return (
    <div className="min-w-0">
      <div className="text-xs text-[var(--text-secondary)]">{label}</div>
      <div className={`mt-0.5 truncate text-xl font-semibold tabular-nums ${valueClass}`}>{value}</div>
      {note && <div className="text-xs text-[var(--text-secondary)]">{note}</div>}
    </div>
  );
}

/** Profit or loss as a chip: sign + amount + %, coloured by direction (sign always in the text). */
export function PnlChip({ value, pnl, pct, large = false }: { value: string; pnl: string; pct: string; large?: boolean }) {
  const n = Number(value); // the raw API amount; `pnl` is the formatted text
  const colour =
    n > 0
      ? "text-[var(--good)] bg-[color-mix(in_srgb,var(--good)_12%,transparent)]"
      : n < 0
        ? "text-[var(--critical)] bg-[color-mix(in_srgb,var(--critical)_12%,transparent)]"
        : "text-[var(--text-secondary)] bg-[var(--surface-2)]";
  return (
    <span className={`inline-flex items-baseline gap-1.5 rounded-md px-2 py-0.5 font-semibold tabular-nums ${colour} ${large ? "text-base" : "text-sm"}`}>
      {pnl}
      <span className="text-xs font-medium opacity-90">{pct}</span>
    </span>
  );
}

/** Loading, error and empty states in one place. A 404 means "nothing yet", not a failure. */
export function QueryState({
  isLoading,
  error,
  empty,
}: {
  isLoading: boolean;
  error: unknown;
  empty: string;
}) {
  if (isLoading) return <p className="text-sm text-[var(--text-secondary)]">Loading…</p>;
  const status = (error as { status?: number } | null)?.status;
  if (!error || status === 404) return <p className="text-sm text-[var(--text-secondary)]">{empty}</p>;
  return (
    <p role="alert" className="text-sm text-[var(--critical)]">
      Could not load data. Is the API running (swing-edge api)?
    </p>
  );
}
