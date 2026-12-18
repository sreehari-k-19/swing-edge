import { expect, test } from "vitest";
import type { PickScorecard, PlanScorecard, TradeBook } from "../../shared/api/client";
import { fillTime, istTime, priceCaption, filtersFromSearch, filtersToParams, applyFilters, buildRows, countRows, friendlyDate, NO_FILTER, rupeePrice, screenSymbols, signedRupees, withLivePrices } from "./allTrades";

const plan: PlanScorecard = {
  trades: [
    { symbol: "INFY", weight: 0.2, entry_day: "2026-12-10", exit_day: "2026-12-16", reason: "open", ret: 0.03, entry_price: "100.00", exit_price: "103.00", stop_price: "80.00", hold_weeks: 2, hold_until: "2026-12-24", target_price: "120.00", example_shares: 8, example_amount: "800.00", example_pnl: "24.00" },
    { symbol: "TCS", weight: 0.1, entry_day: "2026-11-02", exit_day: "2026-11-20", reason: "stop", ret: -0.12, entry_price: "50.00", exit_price: "44.00", stop_price: "40.00", hold_weeks: 2, hold_until: "2026-11-16", target_price: "60.00", example_shares: 2, example_amount: "100.00", example_pnl: "-12.00" },
  ],
  total: 0, benchmark_total: 0, stopped: 1, target_hits: 0, example_capital: "100000",
};
const picks: PickScorecard = {
  periods: [{ as_of: "2026-11-30", fill_day: "2026-12-01", exit_day: "2026-12-31", symbols: ["A", "B"], ret: 0.05, is_open: true, stocks: [{ symbol: "A", buy_price: "10.00", sell_price: "11.00", ret: 0.1, weight: 0.5, example_shares: 5, example_amount: "50.00", example_pnl: "5.00", exit_day: "2026-12-31", exit_reason: "held", held: true, stop_price: "8.50", target_price: "13.00", hold_until: "2026-12-22" }, { symbol: "B", buy_price: "20.00", sell_price: "19.00", ret: -0.05, weight: 0.5, example_shares: 2, example_amount: "40.00", example_pnl: "-2.00", exit_day: "2026-12-31", exit_reason: "held", held: true, stop_price: "17.00", target_price: "26.00", hold_until: "2026-12-22" }] }],
  ai_total: 0, benchmark_total: 0, advice: [], example_capital: "100000",
};
const closed = {
  symbol: "SBIN", quantity: 10, buy_date: "2026-10-01", buy_price: "1", sell_date: "2026-10-20", sell_price: "2",
  days_held: 19, costs: "0", pnl: "5", pnl_pct: 0.02, won: true, cost: "10.00",
};
const v2 = { holdings: [], closed: [closed] } as unknown as TradeBook;

test("merges lanes newest first and tags open or closed", () => {
  const rows = buildRows({ v2, plan, picks });
  expect(rows.map((r) => r.symbol)).toEqual(["INFY", "A", "B", "TCS", "SBIN"]);
  expect(rows[0]).toMatchObject({ lane: "ai_plan", status: "open", exit: null, won: true });
  expect(rows[4]).toMatchObject({ lane: "v2", kind: "account", status: "closed", buy: "1", sell: "2" });
  expect(rows[0]).toMatchObject({ buy: "100.00", sell: "103.00", stop: "80.00", target: "120.00" });
  expect(rows[1]).toMatchObject({ lane: "ai_picks", buy: "10.00", sell: "11.00", stop: "8.50", target: "13.00", weight: 0.5, shares: 5, amount: "50.00" });
  expect(rows[0]).toMatchObject({ weight: 0.2, shares: 8, amount: "800.00", exampleCapital: "100000" });
  expect(rows[1]).toMatchObject({ shares: 5, amount: "50.00" });
  expect(rows[4]).toMatchObject({ shares: 10, amount: "10.00", weight: null });
});

test("filters by lane, kind, outcome and symbol", () => {
  const rows = buildRows({ v2, plan, picks });
  expect(applyFilters(rows, { ...NO_FILTER, kind: "account" })).toHaveLength(1);
  expect(applyFilters(rows, { ...NO_FILTER, lane: "ai_plan", outcome: "lost" }).map((r) => r.symbol)).toEqual(["TCS"]);
  expect(applyFilters(rows, { ...NO_FILTER, status: "open" })).toHaveLength(3);
  expect(applyFilters(rows, { ...NO_FILTER, symbol: " inf " }).map((r) => r.symbol)).toEqual(["INFY"]);
});

test("open trades say when and at what price they will be sold, with the target and the stop", () => {
  const rows = buildRows({ plan, swing: plan, picks });
  const open = rows.filter((r) => r.status === "open");
  const swing = open.find((r) => r.lane === "ai_swing");
  expect(swing?.plan?.when).toContain("24 Dec 2026");
  expect(swing?.plan?.when).toContain("hold 2 weeks");
  expect(swing?.plan?.price).toContain("Target ₹120.00");
  expect(swing?.plan?.price).toContain("Stop ₹80.00");
  expect(open.find((r) => r.lane === "ai_picks")?.plan?.when).toContain("3 weeks");
  expect(rows.filter((r) => r.status === "closed").every((r) => r.plan === null)).toBe(true);
});

test("closed trades show the rupee profit and why they were sold", () => {
  const rows = buildRows({ v2, plan, picks });
  const tcs = rows.find((r) => r.symbol === "TCS");
  expect(tcs).toMatchObject({ profit: "-12.00", soldWhy: "Stop hit: the price fell to the stop." });
  expect(rows.find((r) => r.symbol === "SBIN")).toMatchObject({ profit: "5" });
  expect(rows.find((r) => r.symbol === "SBIN")?.soldWhy).toContain("month-end card");
  expect(rows.filter((r) => r.status === "open").every((r) => r.profit === null && r.soldWhy === null)).toBe(true);
  expect(signedRupees("-720.5")).toBe("−₹720.50");
  expect(signedRupees("880")).toBe("+₹880.00");
});

test("missing lanes give no rows", () => {
  expect(buildRows({})).toEqual([]);
});

test("friendly date, price format and counts", () => {
  expect(friendlyDate("2026-12-15")).toBe("15 Dec 2026");
  expect(friendlyDate("bad")).toBe("bad");
  expect(rupeePrice("2290.5")).toBe("₹2,290.50");
  expect(rupeePrice(null)).toBeNull();
  const rows = buildRows({ plan });
  expect(countRows(rows)).toEqual({ shown: 2, open: 1, closed: 1, winning: 1, losing: 1 });
});

test("filters round-trip through the URL and ignore bad values", () => {
  const f = filtersFromSearch("?tab=all&strategy=ai_plan&status=open&result=lost&stock=INFY");
  expect(f).toEqual({ lane: "ai_plan", kind: "all", status: "open", outcome: "lost", symbol: "INFY" });
  expect(filtersToParams(f)).toEqual({ strategy: "ai_plan", type: null, status: "open", result: "lost", stock: "INFY" });
  expect(filtersFromSearch("?strategy=nope&status=zzz")).toEqual(NO_FILTER);
  expect(filtersToParams(NO_FILTER)).toEqual({ strategy: null, type: null, status: null, result: null, stock: null });
});

test("times: real for live fills, the open for the rest, and a caption on the price", () => {
  expect(istTime("2026-12-15T06:12:00Z")).toBe("11:42 IST");
  const [plan0] = buildRows({ plan });
  expect(plan0 && fillTime(plan0, "buy")).toBe("at the open (9:15)");
  expect(plan0 && fillTime(plan0, "sell")).toBeNull(); // still open
  expect(plan0 && priceCaption(plan0, "2026-12-15", null)).toBe("last close, 15 Dec 2026");
  const live = { ...(plan0 as NonNullable<typeof plan0>), lane: "live_swing" as const, entryAt: "2026-12-15T06:12:00Z" };
  expect(fillTime(live, "buy")).toBe("11:42 IST");
  expect(priceCaption(live, "2026-12-15", "2026-12-15T06:30:05Z")).toBe("live, 12:00 IST");
  const stopped = buildRows({ plan }).find((r) => r.status === "closed");
  expect(stopped && fillTime(stopped, "sell")).toBe("at the open (9:15)");
});

describe("live prices on screen", () => {
  const row = (lane: string, symbol: string, status: string) => ({ lane, symbol, status, sell: "100" }) as unknown as Parameters<typeof screenSymbols>[0][number];
  const rows = [row("v2", "INFY", "open"), row("v3", "TCS", "closed"), row("live_v2", "SBIN", "open")];

  it("asks only for open stocks outside the live lanes", () => {
    expect(screenSymbols(rows)).toEqual(["INFY"]);
  });

  it("replaces the price on those rows only", () => {
    const out = withLivePrices(rows, { prices: { INFY: "101", TCS: "5", SBIN: "7" }, at: "2026-12-17T05:00:00Z" });
    expect(out.map((r) => r.sell)).toEqual(["101", "100", "100"]);
  });
});
