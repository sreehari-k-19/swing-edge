import type { ReactNode } from "react";
import type { TradeBook } from "../../shared/api/client";
import { useBook } from "../../shared/api/hooks";
import { BookSwitch } from "../../shared/ui/BookSwitch";
import { useBookKind } from "../../shared/ui/bookKind";
import { Panel } from "../../shared/ui/Panel";

const EMPTY = {
  paper: "No paper account yet: run swing-edge paper init.",
  real: "No price data yet. Real trades come from the fills you log with swing-edge journal add.",
};

/** Loads the Paper or Real book; shows the switch and a clear empty, error or 409 state. */
export function BookGate({ title, children }: { title: string; children: (book: TradeBook) => ReactNode }) {
  const { kind } = useBookKind();
  const { data, isLoading, error } = useBook(kind);
  if (data) return <>{children(data)}</>;
  const status = (error as { status?: number } | null)?.status;
  let text = EMPTY[kind];
  let alert = false;
  if (isLoading) text = "Loading…";
  else if (status === 409) {
    text = `${(error as Error).message}. Check the fills you logged (swing-edge journal list).`;
    alert = true;
  } else if (error && status !== 404) {
    text = "Could not load data. Is the API running (swing-edge api)?";
    alert = true;
  }
  return (
    <Panel title={title} action={<BookSwitch />}>
      <p role={alert ? "alert" : undefined} className={`text-sm ${alert ? "text-[var(--critical)]" : "text-[var(--text-secondary)]"}`}>
        {text}
      </p>
    </Panel>
  );
}

export function BookNotes({ book }: { book: TradeBook }) {
  const notes: string[] = [];
  if (book.costs_estimated) notes.push("Costs are estimated with the cost model until the broker file gives the exact charges.");
  if (book.kind === "real" && book.budget === null)
    notes.push("Set SWING_REAL_BUDGET in .env to see your budget, cash and how much is used.");
  if (notes.length === 0) return null;
  return (
    <ul className="space-y-1 text-xs text-[var(--text-secondary)]">
      {notes.map((n) => (
        <li key={n}>ⓘ {n}</li>
      ))}
    </ul>
  );
}
