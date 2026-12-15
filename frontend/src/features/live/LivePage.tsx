import { useLiveBook, useLiveStatus } from "../../shared/api/hooks";
import type { LiveBook, LiveStatus } from "../../shared/api/client";
import { day, pct, price, rupees } from "../../shared/lib/format";
import { Panel, QueryState, Stat } from "../../shared/ui/Panel";
import { Table, Td } from "../../shared/ui/Table";

const EXIT: Record<string, string> = { card: "card sell", stop: "stop hit", hold: "hold ended" };

function StatusBar({ s }: { s: LiveStatus }) {
  const when = s.last_poll ? new Date(s.last_poll).toLocaleTimeString() : "never";
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap gap-8">
        <Stat label="Live watch" value={s.running ? "ON" : "OFF"} />
        <Stat label="Market" value={s.market_open ? "open" : "closed"} />
        <Stat label="Stocks watched" value={String(s.watching)} />
        <Stat label="Last poll" value={when} />
      </div>
      <p className="text-sm text-[var(--text-secondary)]">{s.reason}</p>
      {s.last_error ? (
        <p role="alert" className="text-sm text-red-600">
          Price source problem: {s.last_error}
        </p>
      ) : null}
    </div>
  );
}

function Lane({ lane }: { lane: LiveBook["lanes"][number] }) {
  return (
    <div className="space-y-3">
      <h3 className="text-sm font-semibold">{lane.name}</h3>
      <div className="flex flex-wrap gap-8">
        <Stat label="Value (start Rs 1,00,000)" value={rupees(lane.equity)} />
        <Stat label="Total" value={pct(lane.total)} />
        <Stat label="Cash" value={rupees(lane.cash)} />
        <Stat label="Paper fills" value={String(lane.fills)} />
      </div>
      {lane.positions.length > 0 ? (
        <Table
          head={[
            { label: "Held" },
            { label: "Qty", right: true },
            { label: "Bought at", right: true },
            { label: "Live price", right: true },
            { label: "Move", right: true },
            { label: "Stop", right: true },
          ]}
        >
          {lane.positions.map((p) => (
            <tr key={p.symbol} className="border-t border-[var(--grid)]">
              <Td>{p.symbol}</Td>
              <Td right>{p.quantity}</Td>
              <Td right>{price(p.entry_price)}</Td>
              <Td right>{p.last_price ? price(p.last_price) : "–"}</Td>
              <Td right>{p.pnl_pct == null ? "–" : pct(p.pnl_pct)}</Td>
              <Td right>{p.stop_price ? price(p.stop_price) : "–"}</Td>
            </tr>
          ))}
        </Table>
      ) : (
        <p className="text-sm text-[var(--text-secondary)]">Nothing held yet.</p>
      )}
      {lane.trades.length > 0 ? (
        <Table head={[{ label: "Finished" }, { label: "Bought" }, { label: "Ended" }, { label: "Return after costs", right: true }]}>
          {lane.trades.map((t) => (
            <tr key={`${t.symbol}-${t.entry_day}`} className="border-t border-[var(--grid)]">
              <Td>{t.symbol}</Td>
              <Td>{day(t.entry_day)}</Td>
              <Td>
                {EXIT[t.reason] ?? t.reason} {day(t.exit_day)}
              </Td>
              <Td right>{pct(t.pnl_pct)}</Td>
            </tr>
          ))}
        </Table>
      ) : null}
    </div>
  );
}

export function LivePage() {
  const status = useLiveStatus();
  const book = useLiveBook();
  return (
    <div className="space-y-6">
      <Panel title="Live paper watch (untested): while this server runs, waiting cards and AI swing plans fill at the live price">
        {status.data ? <StatusBar s={status.data} /> : <QueryState isLoading={status.isLoading} error={status.error} empty="No status." />}
        <p className="mt-2 text-xs text-[var(--text-secondary)]">
          Paper only. No orders are ever placed. Needs the Upstox token in .env. Results mean little before about 3 months.
        </p>
      </Panel>
      <Panel title="Live paper lanes: same strategies, filled at the live price (compare with the next-open lanes)">
        {book.data ? (
          <div className="space-y-8">
            {book.data.lanes.map((l) => (
              <Lane key={l.name} lane={l} />
            ))}
          </div>
        ) : (
          <QueryState isLoading={book.isLoading} error={book.error} empty="No data." />
        )}
      </Panel>
    </div>
  );
}
