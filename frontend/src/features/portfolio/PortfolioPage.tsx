import type { TradeBook } from "../../shared/api/client";
import { day, pct, price, rupees, shares, signedRupees, tone } from "../../shared/lib/format";
import { BookSwitch } from "../../shared/ui/BookSwitch";
import { Meter } from "../../shared/ui/Meter";
import { Panel, PnlChip, Stat } from "../../shared/ui/Panel";
import { Table, Td } from "../../shared/ui/Table";
import { BookGate, BookNotes } from "../trades/BookGate";
import { holdingStory } from "../trades/story";
import { RiskPanel } from "./RiskPanel";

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

function Budget({ book }: { book: TradeBook }) {
  const used = book.used_pct;
  return (
    <Panel title={`${book.kind === "paper" ? "Paper" : "Real"} money · at the ${day(book.as_of)} close`} action={<BookSwitch />}>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-xs text-[var(--text-secondary)]">Total value</div>
          <div className="text-5xl font-semibold tracking-tight tabular-nums">{rupees(book.equity)}</div>
        </div>
        <div className="text-right">
          <div className="text-xs text-[var(--text-secondary)]">Total profit / loss</div>
          <PnlChip large value={book.total_pnl} pnl={signedRupees(book.total_pnl)} pct={book.return_pct === null ? "" : pct(book.return_pct)} />
        </div>
      </div>

      {book.budget !== null && used !== null && (
        <div className="mt-6">
          <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2 text-sm">
            <span>
              <strong className="tabular-nums">{rupees(book.invested)}</strong>{" "}
              <span className="text-[var(--text-secondary)]">invested of {rupees(book.budget)} budget</span>
            </span>
            <span className="font-semibold tabular-nums">{Math.round(used * 100)}% used</span>
          </div>
          <Meter value={used} label="Budget used" />
          <div className="mt-2 flex justify-between text-xs text-[var(--text-secondary)] tabular-nums">
            <span>In stocks {rupees(book.invested)}</span>
            <span>Cash {book.cash === null ? "-" : rupees(book.cash)}</span>
          </div>
        </div>
      )}

      <div className="mt-6 grid grid-cols-2 gap-5 border-t border-[var(--grid)] pt-5 md:grid-cols-4">
        <Stat label="Budget" value={book.budget === null ? "Not set" : rupees(book.budget)} />
        <Stat label="Cash left" value={book.cash === null ? "-" : rupees(book.cash)} />
        <Stat label="Open P&L" note="stocks still held" value={signedRupees(book.unrealised_pnl)} valueClass={tone(book.unrealised_pnl)} />
        <Stat
          label="Booked P&L"
          note={`${book.summary.trades} closed trade${book.summary.trades === 1 ? "" : "s"}`}
          value={signedRupees(book.summary.realised_pnl)}
          valueClass={tone(book.summary.realised_pnl)}
        />
      </div>
      <div className="mt-4 space-y-2">
        <BookNotes book={book} />
        {book.kind === "paper" && <HowItWorks />}
      </div>
    </Panel>
  );
}

function Holdings({ book }: { book: TradeBook }) {
  if (book.holdings.length === 0) {
    return (
      <Panel title="Holdings">
        <p className="text-sm text-[var(--text-secondary)]">
          {book.kind === "paper"
            ? "All cash. The first buys happen the trading day after the next month-end card."
            : "No open real positions. Log a buy with swing-edge journal add."}
        </p>
      </Panel>
    );
  }
  return (
    <Panel title={`Holdings · ${book.holdings.length}`}>
      <ul className="divide-y divide-[var(--grid)]">
        {book.holdings.map((h) => (
          <li key={h.symbol} className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-2 py-3 md:grid-cols-[1.2fr_1.3fr_1fr_auto]" title={holdingStory(h)}>
            <div className="min-w-0">
              <div className="font-semibold">{h.symbol}</div>
              <div className="text-xs text-[var(--text-secondary)]">
                {shares(h.quantity)} · since {day(h.buy_date)} · {h.days_held} days
              </div>
            </div>
            <div className="order-3 col-span-2 text-sm tabular-nums md:order-none md:col-span-1">
              {price(h.buy_price)} <span className="text-[var(--text-secondary)]">→</span> {price(h.last_price)}
              <div className="text-xs text-[var(--text-secondary)]">buy → now · value {rupees(h.value)}</div>
            </div>
            <div className="order-4 col-span-2 md:order-none md:col-span-1">
              <Meter thin value={h.weight} label={`${h.symbol} share of total value`} />
              <div className="mt-1 text-xs text-[var(--text-secondary)] tabular-nums">{pct(h.weight).replace("+", "")} of total</div>
            </div>
            <div className="text-right">
              <PnlChip value={h.pnl} pnl={signedRupees(h.pnl)} pct={pct(h.pnl_pct)} />
            </div>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-[var(--text-secondary)]">P&L is after buy costs; selling costs come off when the stock is sold.</p>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-[var(--text-secondary)]">Table view</summary>
        <div className="mt-2">
          <Table head={HEAD}>
            {book.holdings.map((h) => (
              <tr key={h.symbol} className="border-t border-[var(--grid)]">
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
        </div>
      </details>
    </Panel>
  );
}

export function PortfolioPage() {
  return (
    <BookGate title="Portfolio">
      {(book) => (
        <div className="space-y-4">
          <Budget book={book} />
          <Holdings book={book} />
          {book.kind === "paper" && <RiskPanel />}
        </div>
      )}
    </BookGate>
  );
}
