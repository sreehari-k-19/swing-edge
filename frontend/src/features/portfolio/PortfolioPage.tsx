import { usePaperBook } from "../../shared/api/hooks";
import { day, pct, price, rupees, signedRupees, tone } from "../../shared/lib/format";
import { Panel, QueryState, Stat } from "../../shared/ui/Panel";
import { Table, Td } from "../../shared/ui/Table";
import { holdingStory } from "../trades/story";

const HEAD = [
  { label: "Stock" },
  { label: "Qty", right: true },
  { label: "Bought on" },
  { label: "Buy price", right: true },
  { label: "Last price", right: true },
  { label: "Value", right: true },
  { label: "P&L", right: true },
  { label: "P&L %", right: true },
  { label: "Weight", right: true },
  { label: "Days", right: true },
];

export function HowItWorks() {
  return (
    <details className="text-sm">
      <summary className="cursor-pointer text-[var(--text-secondary)]">How paper trading works</summary>
      <ol className="mt-2 list-decimal space-y-1 pl-5">
        <li>On the last trading day of each month, after the close, the system ranks stocks by momentum.</li>
        <li>It makes a card: sell stocks that fell out of the top 30, buy the best ones up to 20 holdings.</li>
        <li>The next trading day, the paper account buys and sells at that day's opening price, with costs.</li>
        <li>Every evening it values the holdings at the closing price. Nothing changes until the next month-end.</li>
        <li>No new buys when the market is weak (Nifty below its 200-day average or VIX high).</li>
      </ol>
    </details>
  );
}

export function PortfolioPage() {
  const { data, isLoading, error } = usePaperBook();
  if (!data) {
    return (
      <Panel title="Paper portfolio">
        <QueryState isLoading={isLoading} error={error} empty="No paper account yet: run swing-edge paper init." />
      </Panel>
    );
  }
  return (
    <div className="space-y-4">
      <Panel title={`Paper portfolio · values at the ${day(data.as_of)} close`}>
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
          <Stat label="Total value" value={rupees(data.equity)} />
          <Stat label="Total return" value={pct(data.return_pct)} />
          <Stat label="Cash" value={rupees(data.cash)} />
          <Stat label="Open P&L (held stocks)" value={signedRupees(data.unrealised_pnl)} />
          <Stat label="Booked P&L (sold)" value={signedRupees(data.summary.realised_pnl)} />
          <Stat label="Started with" value={rupees(data.capital)} />
        </div>
        <div className="mt-4">
          <HowItWorks />
        </div>
      </Panel>
      <Panel title={`Holdings (${data.holdings.length})`}>
        {data.holdings.length === 0 ? (
          <p className="text-sm text-[var(--text-secondary)]">
            All cash. The first buys happen the trading day after the next month-end card.
          </p>
        ) : (
          <>
            <Table head={HEAD}>
              {data.holdings.map((h) => (
                <tr key={h.symbol} className="border-t border-[var(--grid)]" title={holdingStory(h)}>
                  <Td className="font-semibold">{h.symbol}</Td>
                  <Td right>{h.quantity}</Td>
                  <Td>{day(h.buy_date)}</Td>
                  <Td right>{price(h.buy_price)}</Td>
                  <Td right>{price(h.last_price)}</Td>
                  <Td right>{rupees(h.value)}</Td>
                  <Td right className={tone(h.pnl)}>{signedRupees(h.pnl)}</Td>
                  <Td right className={tone(h.pnl_pct)}>{pct(h.pnl_pct)}</Td>
                  <Td right>{pct(h.weight).replace("+", "")}</Td>
                  <Td right>{h.days_held}</Td>
                </tr>
              ))}
            </Table>
            <p className="mt-2 text-xs text-[var(--text-secondary)]">
              P&L is after buy costs; selling costs come off when the stock is sold.
            </p>
          </>
        )}
      </Panel>
      {data.holdings.length > 0 && (
        <Panel title="In plain words">
          <ul className="space-y-1 text-sm">
            {data.holdings.map((h) => (
              <li key={h.symbol}>{holdingStory(h)}</li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}
