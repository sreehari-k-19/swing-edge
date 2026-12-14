import { usePaperBook } from "../../shared/api/hooks";
import { day, pct, price, rupees, signedRupees, tone } from "../../shared/lib/format";
import { Panel, QueryState, Stat } from "../../shared/ui/Panel";
import { Table, Tag, Td } from "../../shared/ui/Table";
import { HowItWorks } from "../portfolio/PortfolioPage";
import { tradeStory } from "./story";

const CLOSED_HEAD = [
  { label: "Stock" },
  { label: "Qty", right: true },
  { label: "Bought" },
  { label: "Buy price", right: true },
  { label: "Sold" },
  { label: "Sell price", right: true },
  { label: "Days", right: true },
  { label: "Costs", right: true },
  { label: "P&L", right: true },
  { label: "P&L %", right: true },
  { label: "Result" },
];

const FILL_HEAD = [
  { label: "Date" },
  { label: "Side" },
  { label: "Stock" },
  { label: "Qty", right: true },
  { label: "Price", right: true },
  { label: "Value", right: true },
  { label: "Costs", right: true },
  { label: "From card" },
];

export function TradesPage() {
  const { data, isLoading, error } = usePaperBook();
  if (!data) {
    return (
      <Panel title="Paper trades">
        <QueryState isLoading={isLoading} error={error} empty="No paper account yet: run swing-edge paper init." />
      </Panel>
    );
  }
  const s = data.summary;
  return (
    <div className="space-y-4">
      <Panel title="Closed trades so far">
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <Stat label="Closed trades" value={String(s.trades)} />
          <Stat label="Win rate" value={s.win_rate === null ? "-" : pct(s.win_rate, 0).replace("+", "")} />
          <Stat label="Wins / losses" value={`${s.wins} / ${s.losses}`} />
          <Stat label="Booked P&L" value={signedRupees(s.realised_pnl)} />
        </div>
        {s.best && s.worst && (
          <div className="mt-4 space-y-1 text-sm">
            <p>
              <span className="font-semibold">Best: </span>
              {tradeStory(s.best)}
            </p>
            <p>
              <span className="font-semibold">Worst: </span>
              {tradeStory(s.worst)}
            </p>
          </div>
        )}
        <p className="mt-3 text-xs text-[var(--text-secondary)]">
          Costs paid on closed trades: {rupees(s.costs)}. A trade closes when the monthly card sells the stock.
        </p>
        <div className="mt-3">
          <HowItWorks />
        </div>
      </Panel>

      <Panel title="Latest trades in plain words">
        {data.closed.length === 0 ? (
          <p className="text-sm text-[var(--text-secondary)]">No stock sold yet. Holdings are on the Portfolio page.</p>
        ) : (
          <ul className="space-y-1 text-sm">
            {data.closed.slice(0, 5).map((t) => (
              <li key={`${t.symbol}-${t.buy_date}-${t.sell_date}`}>
                <Tag kind={t.won ? "win" : "loss"} /> {tradeStory(t)}
              </li>
            ))}
          </ul>
        )}
      </Panel>

      {data.closed.length > 0 && (
        <Panel title={`All closed trades (${data.closed.length})`}>
          <Table head={CLOSED_HEAD}>
            {data.closed.map((t) => (
              <tr
                key={`${t.symbol}-${t.buy_date}-${t.sell_date}-${t.quantity}`}
                className="border-t border-[var(--grid)]"
                title={tradeStory(t)}
              >
                <Td className="font-semibold">{t.symbol}</Td>
                <Td right>{t.quantity}</Td>
                <Td>{day(t.buy_date)}</Td>
                <Td right>{price(t.buy_price)}</Td>
                <Td>{day(t.sell_date)}</Td>
                <Td right>{price(t.sell_price)}</Td>
                <Td right>{t.days_held}</Td>
                <Td right>{rupees(t.costs)}</Td>
                <Td right className={tone(t.pnl)}>{signedRupees(t.pnl)}</Td>
                <Td right className={tone(t.pnl_pct)}>{pct(t.pnl_pct)}</Td>
                <Td>
                  <Tag kind={t.won ? "win" : "loss"} />
                </Td>
              </tr>
            ))}
          </Table>
        </Panel>
      )}

      <Panel title={`Every buy and sell (${data.fills.length})`}>
        {data.fills.length === 0 ? (
          <p className="text-sm text-[var(--text-secondary)]">No fills yet. The first comes the day after the month-end card.</p>
        ) : (
          <Table head={FILL_HEAD}>
            {data.fills.map((f, i) => (
              <tr key={`${f.fill_date}-${f.side}-${f.symbol}-${i}`} className="border-t border-[var(--grid)]">
                <Td>{day(f.fill_date)}</Td>
                <Td>
                  <Tag kind={f.side === "buy" ? "buy" : "sell"} />
                </Td>
                <Td className="font-semibold">{f.symbol}</Td>
                <Td right>{f.quantity}</Td>
                <Td right>{price(f.price)}</Td>
                <Td right>{rupees(f.value)}</Td>
                <Td right>{rupees(f.costs)}</Td>
                <Td>{day(f.card_date)}</Td>
              </tr>
            ))}
          </Table>
        )}
        <p className="mt-2 text-xs text-[var(--text-secondary)]">
          Paper fills use the opening price of the day after the card. Costs include brokerage, STT and charges.
        </p>
      </Panel>
    </div>
  );
}
