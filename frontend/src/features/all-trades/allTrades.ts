import type { ChanceBook, LiveBook, PickScorecard, PlanScorecard, TradeBook } from "../../shared/api/client";

export type LaneId = "v2" | "v3" | "live_v2" | "live_swing" | "ai_picks" | "ai_plan" | "ai_swing";
/** account = a paper account with cash and fills; simulated = a what-if scorecard of an AI lane. */
export type Kind = "account" | "simulated";
export type Status = "open" | "closed";

/** Plain-words exit plan. A sale happens at a market price when a rule fires (ADR 0016). */
export interface SellPlan {
  when: string;
  price: string;
}

export interface TradeRow {
  lane: LaneId;
  kind: Kind;
  symbol: string;
  entry: string;
  exit: string | null;
  status: Status;
  shares: number | null; // paper accounts only
  amount: string | null; // rupees paid for the shares, before costs (paper accounts only)
  weight: number | null; // simulated lanes: share of the money, 0 to 1
  liveAt?: string; // set when `sell` is a live price fetched for the screen
  entryAt?: string | null; // real fill time (live lanes only), UTC
  exitAt?: string | null;
  exampleCapital?: string; // set on simulated rows: shares and amount are an example on this money
  buy: string | null; // price paid (simulated fill for the AI lanes)
  sell: string | null; // price sold at, or the latest price while open
  stop: string | null;
  target: string | null; // profit target by formula; null where a lane has none
  plan: SellPlan | null; // how and when an open trade will be sold; null once sold
  result: string; // text, ready to show
  profit: string | null; // closed only: rupee gain from the API (example shares on simulated lanes)
  soldWhy: string | null; // closed only: why it was sold, in plain words
  won: boolean | null; // null: not known yet
  note: string;
}

export const LANES: { id: LaneId; label: string; short: string; kind: Kind; help: string }[] = [
  { id: "v2", label: "v2 momentum (paper account)", short: "v2 momentum", kind: "account",
    help: "The main strategy. Once a month it buys the strongest 15–20 stocks. Practice money only." },
  { id: "v3", label: "v3 chance (paper account)", short: "v3 chance", kind: "account",
    help: "Research strategy that trades on a breakout or a pullback, any day. It failed its backtest, so it is only watched." },
  { id: "live_v2", label: "Live v2 card (paper)", short: "Live v2 card", kind: "account",
    help: "Practice buys of the waiting v2 card, filled at the live price while the market is open." },
  { id: "live_swing", label: "Live AI swing (paper)", short: "Live AI swing", kind: "account",
    help: "Practice buys of the AI swing plan, filled at the live price while the market is open." },
  { id: "ai_picks", label: "AI picks (simulated)", short: "AI picks", kind: "simulated",
    help: "The AI chooses 5 stocks from the momentum top 40. A fixed rule sells them: stop 15% below, target 30% above (2× the stop distance), or after 3 weeks. The AI sets none of these. Untested." },
  { id: "ai_plan", label: "AI full plan (simulated)", short: "AI full plan", kind: "simulated",
    help: "The AI also sets size, stop and hold time (2–3 weeks), inside fixed limits. The target is a formula: 2× the stop distance. Untested." },
  { id: "ai_swing", label: "AI swing (simulated)", short: "AI swing", kind: "simulated",
    help: "Same limits and target formula as the AI full plan, asked on any day with the Ask AI now button. At most 5 open. Untested." },
];

export const laneLabel = (id: LaneId) => LANES.find((l) => l.id === id)?.label ?? id;
export const laneInfo = (id: LaneId) => LANES.find((l) => l.id === id);

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2026-12-15" as "15 Dec 2026". */
export function friendlyDate(iso: string): string {
  const [y, m, d] = iso.split("-");
  const month = MONTHS[Number(m) - 1];
  return y && m && d && month ? `${Number(d)} ${month} ${y}` : iso;
}

/** A rupee gain as "+₹880.00" or "−₹720.00" (display only). */
export function signedRupees(amount: string): string {
  const n = Number(amount);
  if (!Number.isFinite(n)) return amount;
  const text = Math.abs(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return `${n < 0 ? "−" : "+"}₹${text}`;
}

/** A price string as "₹2,290.00" (display only). */
export function rupeePrice(price: string | null): string | null {
  if (price === null) return null;
  const n = Number(price);
  return Number.isFinite(n) ? `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : price;
}

export interface Counts {
  shown: number;
  open: number;
  closed: number;
  winning: number;
  losing: number;
}

const OPEN_TIME = "at the open (9:15)";

/** "11:42 IST" from a UTC timestamp. */
export function istTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const time = new Intl.DateTimeFormat("en-IN", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "Asia/Kolkata" }).format(date);
  return `${time} IST`;
}

/**
 * Time of the buy or the sale. Live lanes store the real fill time. The other lanes fill at the
 * next trading day's open by rule, so no clock time is stored; v3 sells when a level is hit,
 * so its sale time is unknown.
 */
export function fillTime(r: TradeRow, side: "buy" | "sell"): string | null {
  const real = side === "buy" ? r.entryAt : r.exitAt;
  if (real) return istTime(real);
  if (r.lane === "live_v2" || r.lane === "live_swing") return null;
  if (side === "buy") return OPEN_TIME;
  if (r.status === "open" || r.lane === "v3") return null;
  return OPEN_TIME;
}

/** What the "Sold at / now" price is: the sale, the live price, or the last close. */
export function priceCaption(r: TradeRow, closeDate: string | undefined, livePoll: string | null | undefined): string | null {
  if (r.status === "closed") return fillTime(r, "sell") ? `sold ${fillTime(r, "sell")}` : null;
  if (r.lane === "live_v2" || r.lane === "live_swing") return livePoll ? `live, ${istTime(livePoll)}` : "last live price";
  if (r.liveAt) return `live, ${istTime(r.liveAt)}`;
  return closeDate ? `last close, ${friendlyDate(closeDate)}` : "last close";
}

const isLiveLane = (id: LaneId) => id === "live_v2" || id === "live_swing";

/** Open stocks that need a live price for the screen (live lanes already carry one). */
export function screenSymbols(rows: TradeRow[]): string[] {
  const open = rows.filter((r) => r.status === "open" && !isLiveLane(r.lane) && !r.symbol.includes(","));
  return [...new Set(open.map((r) => r.symbol))].sort();
}

/** Show the live price on open rows. Result stays as of the last close: no money maths here. */
export function withLivePrices(rows: TradeRow[], live: { prices: Record<string, string>; at: string } | undefined): TradeRow[] {
  if (!live) return rows;
  return rows.map((r) => {
    const price = live.prices[r.symbol];
    return price && r.status === "open" && !isLiveLane(r.lane) ? { ...r, sell: price, liveAt: live.at } : r;
  });
}

export function countRows(rows: TradeRow[]): Counts {
  return {
    shown: rows.length,
    open: rows.filter((r) => r.status === "open").length,
    closed: rows.filter((r) => r.status === "closed").length,
    winning: rows.filter((r) => r.won === true).length,
    losing: rows.filter((r) => r.won === false).length,
  };
}
const kindOf = (id: LaneId): Kind => LANES.find((l) => l.id === id)?.kind ?? "account";


const V2_PLAN: SellPlan = {
  when: "At a month-end rebalance, if it falls out of the top ranks.",
  price: "No target and no stop yet: a target for v2 is only being tested. Sold at the next day's open after that card.",
};

function levelsText(stop: string | null, target: string | null): string {
  const parts: string[] = [];
  if (target) parts.push(`Target ${rupeePrice(target)} (2× the stop distance above the buy): a day closing at or above it sells at the next open.`);
  if (stop) parts.push(`Stop ${rupeePrice(stop)}: a day closing below it sells at the next open.`);
  return parts.length > 0 ? parts.join(" ") : "Sold at the next open.";
}

const SOLD_WHY: Record<string, string> = {
  stop: "Stop hit: the price fell to the stop.",
  target: "Target reached: profit locked in.",
  hold: "Hold time over: sold as planned.",
  time: "Hold time over (2 to 3 weeks): sold as planned.",
  card: "The month-end card sold it: it left the top ranks.",
  "next list": "A new AI list replaced it.",
  delisted: "Stopped trading: no prices any more.",
  no_data: "Stopped trading: no prices any more.",
};
const V2_SOLD = "Sold by the month-end card: it left the top ranks or its size was cut.";
/** Plain words for an exit reason code from the API. */
export const soldWhy = (reason: string) => SOLD_WHY[reason] ?? reason;

const pct = (x: number) => `${x >= 0 ? "+" : ""}${(x * 100).toFixed(1)}%`;
const rupees = (s: string) => `Rs ${s}`;
const isLoss = (money: string) => money.trim().startsWith("-");

export interface Sources {
  v2?: TradeBook;
  v3?: ChanceBook;
  live?: LiveBook;
  picks?: PickScorecard;
  plan?: PlanScorecard;
  swing?: PlanScorecard;
}

function v2Rows(book: TradeBook | undefined): TradeRow[] {
  if (!book) return [];
  const open = book.holdings.map((h) => ({
    lane: "v2" as const, kind: kindOf("v2"), symbol: h.symbol, entry: h.buy_date, exit: null, status: "open" as const,
    shares: h.quantity, amount: h.cost, weight: null,
    buy: h.buy_price, sell: h.last_price, stop: null, target: null, plan: V2_PLAN,
    result: pct(h.pnl_pct), won: h.pnl_pct > 0, profit: null, soldWhy: null, note: `${h.quantity} shares, held ${h.days_held} days`,
  }));
  const closed = book.closed.map((t) => ({
    lane: "v2" as const, kind: kindOf("v2"), symbol: t.symbol, entry: t.buy_date, exit: t.sell_date, status: "closed" as const,
    shares: t.quantity, amount: t.cost, weight: null,
    buy: t.buy_price, sell: t.sell_price, stop: null, target: null, plan: null,
    result: pct(t.pnl_pct), won: t.won, profit: t.pnl, soldWhy: V2_SOLD, note: `${t.quantity} shares, after costs`,
  }));
  return [...open, ...closed];
}

function v3Rows(book: ChanceBook | undefined): TradeRow[] {
  if (!book) return [];
  const open = book.holdings.map((h) => ({
    lane: "v3" as const, kind: kindOf("v3"), symbol: h.symbol, entry: h.entry_date, exit: null, status: "open" as const,
    shares: h.quantity, amount: h.cost, weight: null,
    buy: h.entry_price, sell: h.last_close, stop: h.stop, target: h.target,
    plan: { when: "When the goal (2R) or the stop is hit, or after 10 to 15 trading days (2 to 3 weeks).", price: `Goal ${rupeePrice(h.target)}, stop ${rupeePrice(h.stop)}. A gap past a level fills at the open.` },
    result: rupees(h.pnl), won: !isLoss(h.pnl), profit: null, soldWhy: null, note: `${h.quantity} shares, target ${h.target}`,
  }));
  const closed = book.trades.map((t) => ({
    lane: "v3" as const, kind: kindOf("v3"), symbol: t.symbol, entry: t.entry_date, exit: t.exit_date, status: "closed" as const,
    shares: t.quantity, amount: t.cost, weight: null,
    buy: t.entry_price, sell: t.exit_price, stop: null, target: null, plan: null,
    result: `${t.r_multiple >= 0 ? "+" : ""}${t.r_multiple.toFixed(2)}R`, won: t.r_multiple > 0,
    profit: t.pnl, soldWhy: soldWhy(t.exit_kind), note: `${t.exit_kind}, ${t.r_multiple.toFixed(2)}R after costs`,
  }));
  return [...open, ...closed];
}

function liveRows(book: LiveBook | undefined): TradeRow[] {
  if (!book) return [];
  return book.lanes.flatMap((lane) => {
    const id: LaneId = lane.name.includes("swing") ? "live_swing" : "live_v2";
    const open = lane.positions.map((p) => ({
      lane: id, kind: kindOf(id), symbol: p.symbol, entry: p.entry_day, exit: null, status: "open" as const,
      shares: p.quantity, amount: p.cost, weight: null, entryAt: p.entry_at,
      buy: p.entry_price, sell: p.last_price, stop: p.stop_price, target: p.target_price,
      plan: id === "live_v2" ? V2_PLAN : { when: "When the live price reaches the target or the stop, or the AI hold time ends.", price: levelsText(p.stop_price, p.target_price) },
      result: p.pnl_pct == null ? "–" : pct(p.pnl_pct), won: p.pnl_pct == null ? null : p.pnl_pct > 0,
      profit: null, soldWhy: null,
      note: `${p.quantity} shares at ${p.entry_price}`,
    }));
    const closed = lane.trades.map((t) => ({
      lane: id, kind: kindOf(id), symbol: t.symbol, entry: t.entry_day, exit: t.exit_day, status: "closed" as const,
      shares: t.quantity, amount: t.cost, weight: null, entryAt: t.entry_at, exitAt: t.exit_at,
      buy: t.entry_price, sell: t.exit_price, stop: null, target: null, plan: null,
      result: pct(t.pnl_pct), won: t.pnl_pct > 0, profit: t.pnl, soldWhy: soldWhy(t.reason), note: `${t.quantity} shares, after costs`,
    }));
    return [...open, ...closed];
  });
}

function planWhen(t: PlanScorecard["trades"][number]): string {
  return `On ${friendlyDate(t.hold_until)} (hold ${t.hold_weeks} weeks from the buy), or sooner if the stop or the target is hit.`;
}

function planRows(card: PlanScorecard | undefined, lane: "ai_plan" | "ai_swing"): TradeRow[] {
  if (!card) return [];
  return card.trades.map((t) => ({
    lane, kind: kindOf(lane), symbol: t.symbol, entry: t.entry_day,
    exit: t.reason === "open" ? null : t.exit_day, status: t.reason === "open" ? ("open" as const) : ("closed" as const),
    shares: t.example_shares, amount: t.example_amount, weight: t.weight, exampleCapital: card.example_capital,
    buy: t.entry_price, sell: t.exit_price, stop: t.stop_price, target: t.target_price,
    plan: t.reason === "open" ? { when: planWhen(t), price: levelsText(t.stop_price, t.target_price) } : null,
    result: pct(t.ret), won: t.ret > 0,
    profit: t.reason === "open" ? null : t.example_pnl, soldWhy: t.reason === "open" ? null : soldWhy(t.reason),
    note: `weight ${Math.round(t.weight * 100)}%${t.reason === "open" ? "" : ", before costs"}`,
  }));
}

function pickRows(card: PickScorecard | undefined): TradeRow[] {
  if (!card) return [];
  return card.periods.flatMap((p): TradeRow[] => {
    if (p.stocks.length === 0) {
      return [{
        lane: "ai_picks", kind: kindOf("ai_picks"), entry: p.fill_day, exit: p.is_open ? null : p.exit_day,
        status: p.is_open ? "open" : "closed", symbol: p.symbols.join(", "), shares: null, amount: null,
        weight: 1 / p.symbols.length, buy: null, sell: null, stop: null, target: null, plan: null,
        result: pct(p.ret), won: p.ret > 0, profit: null, soldWhy: p.is_open ? null : soldWhy("next list"),
        note: `list of ${p.as_of}, equal weight`,
      }];
    }
    return p.stocks.map((x): TradeRow => ({
      lane: "ai_picks", kind: kindOf("ai_picks"), entry: p.fill_day,
      exit: x.held ? null : x.exit_day, status: x.held ? "open" : "closed",
      symbol: x.symbol, shares: x.example_shares ?? null, amount: x.example_amount ?? null,
      weight: x.weight ?? null, exampleCapital: card.example_capital, buy: x.buy_price, sell: x.sell_price,
      stop: x.stop_price, target: x.target_price,
      plan: x.held
        ? {
            when: `On ${friendlyDate(x.hold_until)} (3 weeks from the buy), or sooner if the stop or the target is hit.`,
            price: `${levelsText(x.stop_price, x.target_price)} Fixed rule, not set by the AI.`,
          }
        : null,
      result: pct(x.ret), won: x.ret > 0,
      profit: x.held ? null : x.example_pnl, soldWhy: x.held ? null : soldWhy(x.exit_reason),
      note: `list of ${p.as_of}, before costs`,
    }));
  });
}

/** Merge every lane into one list, newest entry first. Display only: no numbers are computed here. */
export function buildRows(s: Sources): TradeRow[] {
  const rows = [
    ...v2Rows(s.v2), ...v3Rows(s.v3), ...liveRows(s.live),
    ...pickRows(s.picks), ...planRows(s.plan, "ai_plan"), ...planRows(s.swing, "ai_swing"),
  ];
  return rows.sort((a, b) => b.entry.localeCompare(a.entry));
}

export interface Filters {
  lane: LaneId | "all";
  kind: Kind | "all";
  status: Status | "all";
  outcome: "all" | "won" | "lost";
  symbol: string;
}

export const NO_FILTER: Filters = { lane: "all", kind: "all", status: "all", outcome: "all", symbol: "" };

const KINDS: Kind[] = ["account", "simulated"];
const STATUSES: Status[] = ["open", "closed"];
const OUTCOMES = ["won", "lost"] as const;

/** Filters from a query string. Unknown values are ignored, so an old link never breaks the page. */
export function filtersFromSearch(search: string): Filters {
  const get = (name: string) => new URLSearchParams(search).get(name);
  const lane = LANES.find((l) => l.id === get("strategy"))?.id ?? "all";
  const kind = KINDS.find((k) => k === get("type")) ?? "all";
  const status = STATUSES.find((x) => x === get("status")) ?? "all";
  const outcome = OUTCOMES.find((o) => o === get("result")) ?? "all";
  return { lane, kind, status, outcome, symbol: get("stock") ?? "" };
}

/** Query parameters for the filters; a default value gives null (removed from the URL). */
export function filtersToParams(f: Filters): Record<string, string | null> {
  const some = <T extends string>(v: T | "all") => (v === "all" ? null : v);
  return { strategy: some(f.lane), type: some(f.kind), status: some(f.status), result: some(f.outcome), stock: f.symbol.trim() || null };
}

export function applyFilters(rows: TradeRow[], f: Filters): TradeRow[] {
  const q = f.symbol.trim().toLowerCase();
  return rows.filter(
    (r) =>
      (f.lane === "all" || r.lane === f.lane) &&
      (f.kind === "all" || r.kind === f.kind) &&
      (f.status === "all" || r.status === f.status) &&
      (f.outcome === "all" || (f.outcome === "won" ? r.won === true : r.won === false)) &&
      (q === "" || r.symbol.toLowerCase().includes(q)),
  );
}
