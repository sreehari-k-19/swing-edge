import type { ClosedTrade, TradeBook } from "../../shared/api/client";
import { day, pct, price, rupees, shares, signedRupees, tone } from "../../shared/lib/format";
import { BookSwitch } from "../../shared/ui/BookSwitch";
import { Panel, PnlChip, Stat } from "../../shared/ui/Panel";
import { Table, Tag, Td } from "../../shared/ui/Table";
import { BookGate, BookNotes } from "./BookGate";
import { tradeStory } from "./story";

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

/** One finished trade as a card: result first, then buy -> sell, then the small print. */
export function TradeCard({ t, label }: { t: ClosedTrade; label?: string }) {
  return (
    <article className="rounded-lg border border-[var(--grid)] p-4" title={tradeStory(t)} aria-label={tradeStory(t)}>
      <div className="flex items-start justify-between gap-2">
        <div>
          {label && <div className="text-xs uppercase tracking-wide text-[var(--text-secondary)]">{label}</div>}
          <div className="flex items-center gap-2">
            <span className="text-lg font-semibold">{t.symbol}</span>
            <Tag kind={t.won ? "win" : "loss"} />
          </div>
        </div>
        <PnlChip value={t.pnl} pnl={signedRupees(t.pnl)} pct={pct(t.pnl_pct)} />
      </div>
      <div className="mt-3 grid grid-cols-[1fr_auto_1fr] items-center gap-2 text-sm tabular-nums">
        <div>
          <div className="text-xs text-[var(--text-secondary)]">Bought {day(t.buy_date)}</div>
          <div className="font-medium">{price(t.buy_price)}</div>
        </div>
        <span className="text-[var(--text-secondary)]" aria-hidden="true">→</span>
        <div className="text-right">
          <div className="text-xs text-[var(--text-secondary)]">Sold {day(t.sell_date)}</div>
          <div className="font-medium">{price(t.sell_price)}</div>
        </div>
      </div>
      <div className="mt-3 text-xs text-[var(--text-secondary)] tabular-nums">
        {shares(t.quantity)} · held {t.days_held} days · costs {rupees(t.costs)}
      </div>
    </article>
  );
}

function Summary({ book }: { book: TradeBook }) {
  const s = book.summary;
  return (
    <Panel title={`${book.kind === "paper" ? "Paper" : "Real"} trades`} action={<BookSwitch />}>
      <div className="grid grid-cols-2 gap-5 md:grid-cols-4">
        <Stat label="Closed trades" value={String(s.trades)} note={`${s.wins} won · ${s.losses} lost`} />
        <Stat label="Win rate" value={s.win_rate === null ? "-" : `${Math.round(s.win_rate * 100)}%`} />
        <Stat label="Booked P&L" value={signedRupees(s.realised_pnl)} valueClass={tone(s.realised_pnl)} />
        <Stat label="Costs paid" value={rupees(s.costs)} note="on closed trades" />
      </div>
      {s.best && s.worst && s.trades > 1 && (
        <div className="mt-5 grid gap-3 md:grid-cols-2">
          <TradeCard t={s.best} label="Best trade" />
          <TradeCard t={s.worst} label="Worst trade" />
        </div>
      )}
      <div className="mt-4">
        <BookNotes book={book} />
      </div>
    </Panel>
  );
}

function Fills({ book }: { book: TradeBook }) {
  return (
    <Panel title={`Every buy and sell · ${book.fills.length}`}>
      {book.fills.length === 0 ? (
        <p className="text-sm text-[var(--text-secondary)]">
          {book.kind === "paper" ? "No fills yet. The first comes the day after the month-end card." : "No real fills logged yet."}
        </p>
      ) : (
        <Table head={FILL_HEAD}>
          {book.fills.map((f, i) => (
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
      <p className="mt-3 text-xs text-[var(--text-secondary)]">
        {book.kind === "paper"
          ? "Paper fills use the opening price of the day after the card. Costs include brokerage, STT and charges."
          : "Real fills are the ones you logged. Costs are estimated."}
      </p>
    </Panel>
  );
}

export function TradesPage() {
  return (
    <BookGate title="Trades">
      {(book) => (
        <div className="space-y-4">
          <Summary book={book} />
          <Panel title={`Closed trades · ${book.closed.length}`}>
            {book.closed.length === 0 ? (
              <p className="text-sm text-[var(--text-secondary)]">No stock sold yet. Open positions are on the Portfolio page.</p>
            ) : (
              <div className="grid gap-3 md:grid-cols-2">
                {book.closed.map((t) => (
                  <TradeCard key={`${t.symbol}-${t.buy_date}-${t.sell_date}-${t.quantity}`} t={t} />
                ))}
              </div>
            )}
          </Panel>
          <Fills book={book} />
        </div>
      )}
    </BookGate>
  );
}
