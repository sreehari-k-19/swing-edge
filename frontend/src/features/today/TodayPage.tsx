import { useCard, useHealth, useRegime } from "../../shared/api/hooks";
import { AiPanel } from "../ai/AiPanel";
import { PeerPanel } from "../ai/PeerPanel";
import { AlertsPanel } from "../alerts/AlertsPanel";
import { RunCheckButton } from "./RunCheckButton";
import type { Card } from "../../shared/api/client";
import { pct, price } from "../../shared/lib/format";
import { Panel, QueryState } from "../../shared/ui/Panel";

function CardLines({ title, lines }: { title: string; lines: Card["buys"] }) {
  if (lines.length === 0) return null;
  return (
    <div>
      <h3 className="mb-1 text-sm font-semibold">{title}</h3>
      <ul className="text-sm tabular-nums">
        {lines.map((l) => (
          <li key={l.symbol}>
            {l.symbol} × {l.quantity}{" "}
            <span className="text-[var(--text-secondary)]">
              (card {price(l.ref_price)}
              {l.fill_price != null && (
                <>
                  , filled {price(l.fill_price)}
                  {l.slippage_pct != null && ` (${pct(l.slippage_pct)})`}
                </>
              )}
              )
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function TodayPage() {
  const regime = useRegime();
  const health = useHealth();
  const card = useCard();
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Panel title="Market">
        <p className="text-lg">
          Regime: <strong>{regime.data?.regime ?? "unknown"}</strong>
        </p>
        <p className="text-sm text-[var(--text-secondary)]">
          Latest data: {health.data?.latest_data ?? "none"}
        </p>
        <RunCheckButton />
      </Panel>
      <Panel title="Rebalance card">
        {card.data ? (
          <div className="space-y-3">
            <p className="text-sm">
              {card.data.as_of} · <strong>{card.data.status}</strong> · regime {card.data.regime ?? "unknown"}
            </p>
            {card.data.late && card.data.status === "pending" && (
              <p role="alert" className="text-sm font-semibold">
                Late: the market may have opened since this card. Check prices before buying.
              </p>
            )}
            <CardLines title="Sell" lines={card.data.sells} />
            <CardLines title="Buy" lines={card.data.buys} />
            <p className="text-sm">Keep: {card.data.keeps.join(", ") || "-"}</p>
            {card.data.notes.map((n) => (
              <p key={n} className="text-sm text-[var(--text-secondary)]">
                {n}
              </p>
            ))}
            <p className="text-xs text-[var(--text-secondary)]">Paper trading only. Orders fill at the next open.</p>
          </div>
        ) : (
          <QueryState isLoading={card.isLoading} error={card.error} empty="No card yet: the first one comes at the next month-end." />
        )}
      </Panel>
      <div className="md:col-span-2">
        <AiPanel />
        <PeerPanel />
      </div>
      <div className="md:col-span-2">
        <AlertsPanel />
      </div>
    </div>
  );
}
