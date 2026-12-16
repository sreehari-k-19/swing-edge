import { useMutation, useQueryClient } from "@tanstack/react-query";
import { askSwing, ApiError } from "../../shared/api/client";
import { useAiSwing, useSwingScorecard } from "../../shared/api/hooks";
import { Panel, QueryState } from "../../shared/ui/Panel";
import { PlanScore, PlanTable } from "./AiPlanSection";

function AskBar() {
  const client = useQueryClient();
  const ask = useMutation({
    mutationFn: askSwing,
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
          {ask.isPending ? "Asking the AI…" : "Ask AI now"}
        </button>
        <span className="text-xs text-[var(--text-secondary)]">
          The AI reads the latest loaded close plus, in market hours, each stock's live move today. Press Run check first for newer data. Paper buys: this lane at the next open; the Live tab lane at the live price, right away, while the market is open.
        </span>
      </div>
      {message ? <p role="alert" className="text-sm text-red-600">{message}</p> : null}
    </div>
  );
}

export function AiSwingSection() {
  const plan = useAiSwing();
  const card = useSwingScorecard();
  return (
    <Panel title="AI swing, any day (untested, paper only): ask when you want a fresh look">
      <div className="space-y-4">
        <AskBar />
        {plan.data ? (
          <PlanTable data={plan.data} />
        ) : (
          <QueryState isLoading={plan.isLoading} error={plan.error} empty="No AI swing plan yet. Press Ask AI now." />
        )}
        <div>
          <h3 className="mb-1 text-sm font-semibold">Paper result</h3>
          {card.data ? (
            <PlanScore data={card.data} label="AI swing, total (after costs)" />
          ) : (
            <QueryState isLoading={card.isLoading} error={card.error} empty="No data." />
          )}
        </div>
        <p className="text-xs text-[var(--text-secondary)]">
          Limits: weight 5–30%, stop 10–25% below the buy price, hold 2–3 weeks, a profit target at 2× the stop distance above the buy (by formula), at most 5 open, no re-buy for 30 days
          after a stop-out. The AI never sets a price target or places an order. Not tested on history. Check every line
          yourself.
        </p>
      </div>
    </Panel>
  );
}
