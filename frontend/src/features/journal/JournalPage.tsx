import { useFills } from "../../shared/api/hooks";
import { Panel, QueryState } from "../../shared/ui/Panel";

export function JournalPage() {
  const { data, isLoading, error } = useFills();
  return (
    <Panel title="Journal: your fills">
      {!data ? (
        <QueryState isLoading={isLoading} error={error} empty="No fills logged." />
      ) : data.length === 0 ? (
        <p className="text-sm text-[var(--text-secondary)]">
          No fills logged yet. Use: swing-edge journal add DATE SYMBOL buy|sell QTY PRICE --card CARD_DATE
        </p>
      ) : (
        <table className="w-full text-sm tabular-nums">
          <thead className="text-left text-[var(--text-secondary)]">
            <tr>
              <th>Date</th>
              <th>Side</th>
              <th>Symbol</th>
              <th className="text-right">Qty</th>
              <th className="text-right">Price</th>
              <th>Card</th>
              <th>Note</th>
            </tr>
          </thead>
          <tbody>
            {data.map((f, i) => (
              <tr key={`${f.fill_date}-${f.symbol}-${i}`} className="border-t border-[var(--grid)]">
                <td>{f.fill_date}</td>
                <td>{f.side}</td>
                <td>{f.symbol}</td>
                <td className="text-right">{f.quantity}</td>
                <td className="text-right">₹{f.price}</td>
                <td>{f.card_date ?? "-"}</td>
                <td>{f.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
