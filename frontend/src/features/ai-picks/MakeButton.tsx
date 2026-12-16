import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../../shared/api/client";

/** Button that asks the AI now (paper only). Refreshes the AI and lane panels when done. */
export function MakeButton({ label, run, note }: { label: string; run: () => Promise<unknown>; note: string }) {
  const client = useQueryClient();
  const ask = useMutation({
    mutationFn: run,
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ["ai"] });
      void client.invalidateQueries({ queryKey: ["lanes"] });
    },
  });
  const message = ask.error instanceof ApiError ? ask.error.message : ask.error ? "Could not ask the AI." : null;
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={ask.isPending}
          onClick={() => ask.mutate()}
          className="rounded border border-[var(--grid)] px-3 py-1 text-sm font-semibold disabled:opacity-50"
        >
          {ask.isPending ? "Asking the AI…" : label}
        </button>
        <span className="text-xs text-[var(--text-secondary)]">{note}</span>
      </div>
      {message ? (
        <p role="alert" className="text-sm text-red-600">
          {message}
        </p>
      ) : null}
    </div>
  );
}
