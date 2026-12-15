import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { getJson, startRunCheck, type RunCheck } from "../../shared/api/client";

const POLL_MS = 5000;

/** Starts the evening check (for days the Mac was off). It places no orders. */
export function RunCheckButton() {
  const client = useQueryClient();
  const state = useQuery({
    queryKey: ["run-check"],
    queryFn: () => getJson<RunCheck>("/run-check"),
    refetchInterval: (query) => (query.state.data?.running ? POLL_MS : false),
  });
  const start = useMutation({
    mutationFn: startRunCheck,
    onSettled: () => client.invalidateQueries({ queryKey: ["run-check"] }),
  });
  const running = state.data?.running === true || start.isPending;
  const wasRunning = useRef(false);
  useEffect(() => {
    if (wasRunning.current && !running) void client.invalidateQueries(); // new data on every panel
    wasRunning.current = running;
  }, [running, client]);
  return (
    <div className="mt-3 space-y-1">
      <button
        type="button"
        disabled={running}
        onClick={() => start.mutate()}
        className="rounded bg-[var(--series-1)] px-3 py-1 text-sm text-white disabled:opacity-60"
      >
        {running ? "Checking… (a few minutes)" : "Run check now"}
      </button>
      {start.isError && <p role="alert" className="text-sm">{start.error.message}</p>}
      {state.data?.last_exit != null && state.data.last_exit !== 0 && !running && (
        <p role="alert" className="text-sm">
          The check reported a problem. See System health.
        </p>
      )}
    </div>
  );
}
