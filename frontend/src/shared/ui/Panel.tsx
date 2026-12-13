import type { ReactNode } from "react";

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-[var(--grid)] bg-[var(--surface-1)] p-4">
      <h2 className="mb-3 text-sm font-semibold text-[var(--text-secondary)]">{title}</h2>
      {children}
    </section>
  );
}

export function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-xs text-[var(--text-secondary)]">{label}</div>
      <div className="text-2xl font-semibold tabular-nums">{value}</div>
    </div>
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
