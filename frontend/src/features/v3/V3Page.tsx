import { useMutation, useQueryClient } from "@tanstack/react-query";
import { setChanceSwitch } from "../../shared/api/client";
import { useChanceBook } from "../../shared/api/hooks";
import type { ChanceBook } from "../../shared/api/client";
import { day, pct, price, rupees, signedRupees } from "../../shared/lib/format";
import { Panel, QueryState, Stat } from "../../shared/ui/Panel";
import { Table, Td } from "../../shared/ui/Table";

const EXIT: Record<string, string> = { stop: "stop hit", target: "goal reached", time: "time limit", no_data: "no more prices" };

function SwitchBar({ enabled }: { enabled: boolean }) {
  const client = useQueryClient();
  const set = useMutation({
    mutationFn: setChanceSwitch,
    onSettled: () => client.invalidateQueries({ queryKey: ["v3"] }),
  });
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm">
          New buys: <strong>{enabled ? "ON" : "OFF"}</strong>
        </span>
        <button
          type="button"
          disabled={set.isPending}
          onClick={() => set.mutate(!enabled)}
          className="rounded bg-[var(--series-1)] px-3 py-1 text-sm text-white disabled:opacity-60"
        >
          {enabled ? "Stop new buys" : "Start new buys"}
        </button>
      </div>
      <p className="text-xs text-[var(--text-secondary)]">
        Stop blocks new buys only. Stops, goals and time exits always run. Days off are logged.
      </p>
      {set.isError && <p role="alert" className="text-sm">{set.error.message}</p>}
    </div>
  );
}

function Card({ book }: { book: ChanceBook }) {
  if (book.pending.length === 0) {
    return (
      <p className="text-sm text-[var(--text-secondary)]">
        Nothing to buy at the next open{book.enabled ? "." : " (new buys are off)."}
      </p>
    );
  }
  return (
    <Table head={[{ label: "Stock" }, { label: "Shares", right: true }, { label: "Signal close", right: true }, { label: "Signal day" }]}>
      {book.pending.map((o) => (
        <tr key={o.symbol} className="border-t border-[var(--grid)]">
          <Td className="font-semibold">{o.symbol}</Td>
          <Td right>{o.quantity}</Td>
          <Td right>{price(o.ref_price)}</Td>
          <Td>{day(o.signal_date)}</Td>
        </tr>
      ))}
    </Table>
  );
}

function Holdings({ book }: { book: ChanceBook }) {
  if (book.holdings.length === 0) return <p className="text-sm text-[var(--text-secondary)]">No open v3 positions.</p>;
  return (
    <Table
      head={[{ label: "Stock" }, { label: "Shares", right: true }, { label: "Bought at", right: true }, { label: "Stop", right: true }, { label: "Goal", right: true }, { label: "Day", right: true }, { label: "Profit/loss", right: true }]}
    >
      {book.holdings.map((h) => (
        <tr key={h.symbol} className="border-t border-[var(--grid)]">
          <Td className="font-semibold">{h.symbol}</Td>
          <Td right>{h.quantity}</Td>
          <Td right>{price(h.entry_price)}</Td>
          <Td right>{price(h.stop)}</Td>
          <Td right>{price(h.target)}</Td>
          <Td right>{h.days_held}</Td>
          <Td right>{signedRupees(h.pnl)}</Td>
        </tr>
      ))}
    </Table>
  );
}

function Trades({ book }: { book: ChanceBook }) {
  if (book.trades.length === 0) return <p className="text-sm text-[var(--text-secondary)]">No finished v3 trades yet.</p>;
  return (
    <Table head={[{ label: "Stock" }, { label: "Bought" }, { label: "Ended" }, { label: "How" }, { label: "Result", right: true }, { label: "R", right: true }]}>
      {book.trades.map((t) => (
        <tr key={`${t.symbol}-${t.entry_date}`} className="border-t border-[var(--grid)]">
          <Td className="font-semibold">{t.symbol}</Td>
          <Td>{day(t.entry_date)}</Td>
          <Td>{day(t.exit_date)}</Td>
          <Td>{EXIT[t.exit_kind] ?? t.exit_kind}</Td>
          <Td right>{signedRupees(t.pnl)}</Td>
          <Td right>{t.r_multiple.toFixed(2)}</Td>
        </tr>
      ))}
    </Table>
  );
}

export function V3Page() {
  const q = useChanceBook();
  return (
    <div className="space-y-4">
      <p role="note" className="rounded border border-[var(--grid)] p-3 text-sm">
        v3 &quot;trade on chance&quot; failed its backtest gate. This is a paper research lane next to v2: suggestions only, no
        orders, no real money. Its own account, separate from v2.
      </p>
      {q.data ? (
        <>
          <Panel title={`v3 paper account · at the ${day(q.data.as_of)} close`}>
            <div className="space-y-3">
              <div className="flex flex-wrap gap-8">
                <Stat label="Equity" value={rupees(q.data.equity)} />
                <Stat label="Return" value={pct(q.data.return_pct)} />
                <Stat label="Cash" value={rupees(q.data.cash)} />
                <Stat label="Started with" value={rupees(q.data.capital)} />
              </div>
              <SwitchBar enabled={q.data.enabled} />
            </div>
          </Panel>
          <Panel title="Card: buys for the next open (suggestions)">
            <Card book={q.data} />
          </Panel>
          <Panel title={`Holdings · ${q.data.holdings.length}`}>
            <Holdings book={q.data} />
          </Panel>
          <Panel title={`Finished trades · ${q.data.trades.length}`}>
            <Trades book={q.data} />
          </Panel>
        </>
      ) : (
        <Panel title="v3 paper account">
          <QueryState
            isLoading={q.isLoading}
            error={q.error}
            empty="No v3 paper account yet. Open one: swing-edge chance paper-init --capital 1000000"
          />
        </Panel>
      )}
    </div>
  );
}
