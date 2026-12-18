import { useState, type ReactNode } from "react";
import { withParams, writeSearch } from "../../shared/lib/urlState";
import { ApiError } from "../../shared/api/client";
import {
  useBook,
  useChanceBook,
  useLiveBook,
  useLivePrices,
  useLiveStatus,
  usePickScorecard,
  usePlanScorecard,
  useSwingScorecard,
} from "../../shared/api/hooks";
import { InfoTip } from "../../shared/ui/InfoTip";
import { Panel } from "../../shared/ui/Panel";
import {
  applyFilters,
  buildRows,
  countRows,
  filtersFromSearch,
  filtersToParams,
  fillTime,
  friendlyDate,
  priceCaption,
  screenSymbols,
  withLivePrices,
  LANES,
  laneInfo,
  NO_FILTER,
  rupeePrice,
  signedRupees,
  type Filters,
  type LaneId,
  type TradeRow,
} from "./allTrades";

const FIELD = "rounded-md border border-[var(--grid)] bg-[var(--surface-1)] px-2 py-1.5 text-sm";
const LIVE_LANES: LaneId[] = ["live_v2", "live_swing"];
// Strategies that never set a stop; for the rest a missing stop means "not in the data".
const NO_STOP: LaneId[] = ["v2", "ai_picks", "live_v2"];

function Field({ label, tip, children }: { label: string; tip: ReactNode; children: ReactNode }) {
  return (
    <div className="min-w-[9rem] flex-1">
      <div className="mb-1 text-xs font-medium text-[var(--text-secondary)]">
        {label}
        <InfoTip label={label}>{tip}</InfoTip>
      </div>
      {children}
    </div>
  );
}

function FilterBar({ value, onChange }: { value: Filters; onChange: (f: Filters) => void }) {
  const set = <K extends keyof Filters>(key: K, v: Filters[K]) => onChange({ ...value, [key]: v });
  return (
    <div className="flex flex-wrap items-end gap-3" role="search" aria-label="Trade filters">
      <Field label="Strategy" tip="A strategy is one set of rules for choosing stocks. Pick one to see only its trades.">
        <select aria-label="Strategy" className={`${FIELD} w-full`} value={value.lane} onChange={(e) => set("lane", e.target.value as Filters["lane"])}>
          <option value="all">All strategies</option>
          {LANES.map((l) => (
            <option key={l.id} value={l.id}>
              {l.label}
            </option>
          ))}
        </select>
      </Field>
      <Field
        label="Type"
        tip={
          <>
            <strong>Paper account:</strong> practice money with cash and fills, like a real account.
            <br />
            <strong>Simulated:</strong> a what-if scorecard of an AI list. No cash is kept.
          </>
        }
      >
        <select aria-label="Type" className={`${FIELD} w-full`} value={value.kind} onChange={(e) => set("kind", e.target.value as Filters["kind"])}>
          <option value="all">All types</option>
          <option value="account">Paper account</option>
          <option value="simulated">Simulated (AI)</option>
        </select>
      </Field>
      <Field label="Status" tip="Open means the stock is still held. Closed means it was sold.">
        <select aria-label="Status" className={`${FIELD} w-full`} value={value.status} onChange={(e) => set("status", e.target.value as Filters["status"])}>
          <option value="all">Open and closed</option>
          <option value="open">Open (still held)</option>
          <option value="closed">Closed (sold)</option>
        </select>
      </Field>
      <Field label="Result" tip="Winning means the price is above what was paid. Losing means it is below.">
        <select aria-label="Result" className={`${FIELD} w-full`} value={value.outcome} onChange={(e) => set("outcome", e.target.value as Filters["outcome"])}>
          <option value="all">Wins and losses</option>
          <option value="won">Winning only</option>
          <option value="lost">Losing only</option>
        </select>
      </Field>
      <Field label="Stock" tip="Type part of a stock symbol, for example INFY.">
        <input aria-label="Stock" className={`${FIELD} w-full`} value={value.symbol} placeholder="e.g. INFY" onChange={(e) => set("symbol", e.target.value)} />
      </Field>
      <button type="button" className={`${FIELD} font-medium`} onClick={() => onChange(NO_FILTER)}>
        Clear filters
      </button>
    </div>
  );
}

function Tile({ label, value, tip }: { label: string; value: number; tip: string }) {
  return (
    <div className="min-w-[6rem] rounded-lg bg-[var(--surface-2)] px-3 py-2">
      <div className="text-xs text-[var(--text-secondary)]">
        {label}
        <InfoTip label={label}>{tip}</InfoTip>
      </div>
      <div className="text-xl font-semibold tabular-nums">{value}</div>
    </div>
  );
}

function Chip({ tone, children }: { tone: "good" | "bad" | "plain"; children: ReactNode }) {
  const colour =
    tone === "good"
      ? "text-[var(--good)] bg-[color-mix(in_srgb,var(--good)_12%,transparent)]"
      : tone === "bad"
        ? "text-[var(--critical)] bg-[color-mix(in_srgb,var(--critical)_12%,transparent)]"
        : "text-[var(--text-secondary)] bg-[var(--surface-2)]";
  return <span className={`inline-block whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-semibold tabular-nums ${colour}`}>{children}</span>;
}

function Head({ label, tip, right = false }: { label: string; tip: ReactNode; right?: boolean }) {
  return (
    <th scope="col" className={`whitespace-nowrap py-2 pr-4 text-xs font-medium text-[var(--text-secondary)] ${right ? "text-right" : "text-left"}`}>
      {label}
      <InfoTip label={label}>{tip}</InfoTip>
    </th>
  );
}

function targetCell(r: TradeRow): ReactNode {
  if (r.target) return rupeePrice(r.target);
  if (NO_STOP.includes(r.lane)) return <span className="text-[var(--text-secondary)]">No target</span>;
  return "–";
}

function stopCell(r: TradeRow): ReactNode {
  if (r.stop) return rupeePrice(r.stop);
  if (NO_STOP.includes(r.lane)) return <span className="text-[var(--text-secondary)]">No stop</span>;
  return "–";
}

function sizeCell(r: TradeRow): ReactNode {
  if (typeof r.shares !== "number") return "–";
  return (
    <>
      <div>
        {r.shares.toLocaleString("en-IN")} {r.shares === 1 ? "share" : "shares"}
      </div>
      <div className="text-xs text-[var(--text-secondary)]">{rupeePrice(r.amount) ?? "–"} total</div>
      {r.exampleCapital ? (
        <div className="text-[10px] uppercase tracking-wide text-[var(--text-secondary)]">
          example on {rupeePrice(r.exampleCapital)}
        </div>
      ) : null}
    </>
  );
}

function TradeTable({ rows, closeDate, livePoll }: { rows: TradeRow[]; closeDate: string | undefined; livePoll: string | null | undefined }) {
  return (
    <div className="table-scroll">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-[var(--grid)]">
            <Head label="Stock" tip="The company's NSE symbol. The grey line is a short note on how the trade was made." />
            <Head label="Strategy" tip="Which set of rules chose this stock. The badge tells you if it is a paper account or a simulated AI list." />
            <Head label="Bought" tip="The day and time of the practice buy. Live lanes show the real fill time. The other lanes buy at the next trading day's opening price, so they show 'at the open (9:15)'." />
            <Head
              label="How much"
              right
              tip="How many shares were bought and the total rupees paid (shares × buy price, before costs). Simulated AI lanes keep no cash, so their shares are an EXAMPLE: what the same weight would buy if you had the money shown under it."
            />
            <Head label="Buy price" right tip="The price paid for one share." />
            <Head label="Sold" tip="The day and time it was sold. 'Still held' means it is not sold yet. A sale by a target, a stop or at a month-end card happens at the open of the next day." />
            <Head label="Sold at / now" right tip="Sold trades: the price it was sold at. Held trades: only the latest market price, so it changes. The grey line says if it is the last close or a live price. It is not a planned sell price." />
            <Head label="Target" right tip="A profit target: if the price closes at or above it, the plan sells to lock in the gain. For the AI lanes it is set by formula at 2× the stop distance above the buy, never by the AI. 'No target' means this strategy has none." />
            <Head label="Stop" right tip="A stop is a safety price. If the stock falls to it, the plan sells to limit the loss. 'No stop' means this strategy does not use one." />
            <Head
              label="Result"
              right
              tip="Gain or loss since the buy price, in percent (v3 shows R: the gain in units of the risk taken). Green is a gain, red is a loss. Sold trades also show the profit in rupees: after costs for paper accounts, before costs on the example shares for the simulated AI lanes."
            />
            <Head label="Status" tip="Open: still held. Closed: sold." />
            <Head
              label="Sell plan / why sold"
              tip="For stocks still held: when the rules will sell it, and at what price. For sold stocks: which rule sold it (the stop, the target, the end of the hold time or the month-end card)."
            />
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => {
            const info = laneInfo(r.lane);
            return (
              <tr key={`${r.lane}-${r.symbol}-${r.entry}-${i}`} className="border-b border-[var(--grid)] last:border-0 align-top">
                <td className="py-2.5 pr-4">
                  <div className="font-semibold">{r.symbol}</div>
                  <div className="text-xs text-[var(--text-secondary)]">{r.note}</div>
                </td>
                <td className="py-2.5 pr-4">
                  <div className="whitespace-nowrap">
                    {info?.short ?? r.lane}
                    {info ? <InfoTip label={info.short}>{info.help}</InfoTip> : null}
                  </div>
                  <Chip tone="plain">{r.kind === "account" ? "Paper account" : "Simulated"}</Chip>
                </td>
                <td className="whitespace-nowrap py-2.5 pr-4">
                  <div>{friendlyDate(r.entry)}</div>
                  <div className="text-xs text-[var(--text-secondary)]">{fillTime(r, "buy") ?? "time not stored"}</div>
                </td>
                <td className="whitespace-nowrap py-2.5 pr-4 text-right tabular-nums">{sizeCell(r)}</td>
                <td className="whitespace-nowrap py-2.5 pr-4 text-right tabular-nums">{rupeePrice(r.buy) ?? "–"}</td>
                <td className="whitespace-nowrap py-2.5 pr-4">
                  {r.exit ? (
                    <>
                      <div>{friendlyDate(r.exit)}</div>
                      <div className="text-xs text-[var(--text-secondary)]">{fillTime(r, "sell") ?? "time not stored"}</div>
                    </>
                  ) : (
                    <span className="text-[var(--text-secondary)]">Still held</span>
                  )}
                </td>
                <td className="whitespace-nowrap py-2.5 pr-4 text-right tabular-nums">
                  {r.status === "open" && (LIVE_LANES.includes(r.lane) || r.liveAt) ? (
                    <span className="mr-1.5 inline-block rounded bg-[var(--series-1)] px-1.5 py-0.5 align-middle text-[10px] font-semibold uppercase text-white">Live</span>
                  ) : null}
                  <div>{rupeePrice(r.sell) ?? "–"}</div>
                  {priceCaption(r, closeDate, livePoll) ? (
                    <div className="text-xs text-[var(--text-secondary)]">{priceCaption(r, closeDate, livePoll)}</div>
                  ) : null}
                </td>
                <td className="whitespace-nowrap py-2.5 pr-4 text-right tabular-nums">{targetCell(r)}</td>
                <td className="whitespace-nowrap py-2.5 pr-4 text-right tabular-nums">{stopCell(r)}</td>
                <td className="py-2.5 pr-4 text-right">
                  <Chip tone={r.won === null ? "plain" : r.won ? "good" : "bad"}>{r.result}</Chip>
                  {r.liveAt ? <div className="mt-0.5 text-[10px] text-[var(--text-secondary)]">at last close</div> : null}
                  {r.profit !== null ? (
                    <div className="mt-1 whitespace-nowrap tabular-nums">
                      <span className={`text-sm font-semibold ${r.won ? "text-[var(--good)]" : "text-[var(--critical)]"}`}>{signedRupees(r.profit)}</span>
                      <div className="text-[10px] text-[var(--text-secondary)]">{r.kind === "simulated" ? "example, before costs" : "after costs"}</div>
                    </div>
                  ) : null}
                </td>
                <td className="py-2.5 pr-4">
                  <Chip tone="plain">{r.status === "open" ? "Open" : "Closed"}</Chip>
                </td>
                <td className="min-w-[16rem] max-w-sm py-2.5 text-xs leading-relaxed">
                  {r.plan ? (
                    <>
                      <div>
                        <span className="font-semibold">When:</span> {r.plan.when}
                      </div>
                      <div className="text-[var(--text-secondary)]">
                        <span className="font-semibold">Price:</span> {r.plan.price}
                      </div>
                    </>
                  ) : (
                    <div>
                      <span className="font-semibold">Why sold:</span> {r.soldWhy ?? "Not stored."}
                    </div>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Freshness({ asOf }: { asOf: string | undefined }) {
  const status = useLiveStatus();
  const live = status.data;
  const updating = live?.running === true && live.market_open;
  const lastClose = asOf ? ` (${friendlyDate(asOf)})` : "";
  const why = !live ? "" : !live.running ? ` Live watch is off: ${live.reason}.` : " The market is closed.";
  return (
    <div className="rounded-lg bg-[var(--surface-2)] p-3 text-xs leading-relaxed text-[var(--text-secondary)]" role="status">
      <div>
        <strong className="text-[var(--text-primary)]">Prices in this table</strong> are the last daily close{lastClose}.
        In market hours, open rows marked Live show the live price instead. Result, Winning and Losing on those rows stay as of the last close (the two live paper lanes use the live price).
      </div>
      <div>
        <span className="mr-1 inline-block rounded bg-[var(--series-1)] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-white">Live</span>
        rows use the live price and refresh every 5 seconds
        {updating ? ` (last update ${live?.last_poll ? new Date(live.last_poll).toLocaleTimeString("en-IN") : "waiting"}).` : `, but are not updating now.${why}`}
      </div>
    </div>
  );
}

function HowToRead() {
  return (
    <details open className="rounded-lg border border-[var(--grid)] p-3 text-sm">
      <summary className="cursor-pointer font-semibold">How to read this page</summary>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-[var(--text-secondary)]">
        <li>Each row is one stock bought with practice money. Nothing here is a real order.</li>
        <li>Read a row left to right: what was bought, by which strategy, when, at what price, and how it stands now.</li>
        <li>Hover or tap the small <strong>i</strong> next to any heading for a plain explanation.</li>
        <li>Use the filters to look at one strategy, only open trades, or only losses.</li>
        <li>Results are early. A few days of paper trades say very little about a strategy.</li>
      </ul>
    </details>
  );
}

// 404 means "nothing yet" for a lane; any other error is shown.
const realError = (e: unknown) => (e instanceof ApiError && e.status === 404 ? null : e);

export function AllTradesPage() {
  const [filters, setFiltersState] = useState<Filters>(() => filtersFromSearch(window.location.search));
  // Filters live in the URL, so a refresh or a shared link keeps them.
  const setFilters = (next: Filters) => {
    setFiltersState(next);
    writeSearch(withParams(window.location.search, filtersToParams(next)));
  };
  const v2 = useBook("paper");
  const v3 = useChanceBook();
  const live = useLiveBook();
  const liveStatus = useLiveStatus();
  const picks = usePickScorecard();
  const plan = usePlanScorecard();
  const swing = useSwingScorecard();
  const base = buildRows({ v2: v2.data, v3: v3.data, live: live.data, picks: picks.data, plan: plan.data, swing: swing.data });
  const screen = useLivePrices(screenSymbols(base));
  const all = withLivePrices(base, screen.data);
  const rows = applyFilters(all, filters);
  const counts = countRows(rows);
  const queries = [v2, v3, live, picks, plan, swing];
  // Show what has arrived at once; slow strategies fill in later (no blank "Loading" screen).
  const waiting = queries.filter((q) => q.isLoading).length;
  const refreshing = waiting === 0 && queries.some((q) => q.isFetching);
  const failed = queries.map((q) => realError(q.error)).find(Boolean);
  return (
    <div className="space-y-4">
      <div role="note" className="rounded-lg border-2 border-[var(--text-primary)] p-3 text-sm">
        <strong>Paper only. No real orders.</strong> This is practice money. AI lists are untested, so do not trade real
        money from them. This is not a promise of returns.
      </div>
      <Freshness asOf={v2.data?.as_of} />
      <HowToRead />
      <div className="flex flex-wrap gap-3">
        <Tile label="Shown" value={counts.shown} tip={`Trades that match your filters, out of ${all.length} in total.`} />
        <Tile label="Open" value={counts.open} tip="Stocks still held in practice." />
        <Tile label="Closed" value={counts.closed} tip="Stocks already sold." />
        <Tile label="Winning" value={counts.winning} tip="Trades whose price is above the buy price right now." />
        <Tile label="Losing" value={counts.losing} tip="Trades whose price is below the buy price right now." />
      </div>
      <Panel title="All trades">
        <div className="space-y-4">
          <FilterBar value={filters} onChange={setFilters} />
          {failed ? (
            <p role="alert" className="text-sm text-[var(--critical)]">
              Could not load some strategies. Is the API running?
            </p>
          ) : null}
          {waiting > 0 && all.length > 0 ? (
            <p role="status" className="text-xs text-[var(--text-secondary)]">
              Still loading {waiting} of {queries.length} strategies. More rows may appear.
            </p>
          ) : refreshing ? (
            <p role="status" className="text-xs text-[var(--text-secondary)]">Updating in the background…</p>
          ) : null}
          {waiting > 0 && all.length === 0 ? (
            <p className="text-sm text-[var(--text-secondary)]">Loading…</p>
          ) : rows.length === 0 ? (
            <p className="text-sm text-[var(--text-secondary)]">
              {all.length === 0 ? "No paper trades yet. The first v2 card is made at the 31 Dec close." : "No trade matches these filters. Try Clear filters."}
            </p>
          ) : (
            <TradeTable rows={rows} closeDate={v2.data?.as_of} livePoll={liveStatus.data?.last_poll} />
          )}
        </div>
      </Panel>
    </div>
  );
}
