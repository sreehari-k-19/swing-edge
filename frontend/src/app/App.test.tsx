import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { App } from "./App";

const RESPONSES: Record<string, [number, unknown]> = {
  "/api/regime": [200, { day: "2026-12-11", regime: "bullish" }],
  "/api/health": [200, { latest_data: "2026-12-11", jobs: [{ name: "daily:load", status: "ok", started_at: "2026-12-11 13:00:00" }] }],
  "/api/paper/card": [
    200,
    {
      as_of: "2026-11-30",
      status: "pending",
      regime: "bullish",
      sells: [],
      buys: [{ symbol: "ABC", quantity: 10, ref_price: "100.5" }],
      keeps: [],
      notes: [],
    },
  ],
  "/api/run-check": [200, { running: false, last_exit: null }],
  "/api/paper/status": [404, { detail: "no paper account" }],
  "/api/paper/book": [404, { detail: "no paper account" }],
  "/api/paper/equity": [200, []],
  "/api/ai/peers": [
    200,
    {
      as_of: "2026-11-30",
      stocks: [
        {
          symbol: "ABC",
          sector: "IT",
          contradiction: "Strong price momentum, but weaker than sector peers on: ROE.",
          metrics: [{ label: "ROE", value: 5, median: 20, peers: 3, better: false }],
        },
      ],
    },
  ],
  "/api/v3/book": [
    200,
    {
      as_of: "2026-12-16", capital: "1000000.00", cash: "900000.00", equity: "1001000.00", return_pct: 0.001, enabled: false,
      holdings: [{ symbol: "ABC", entry_date: "2026-12-15", entry_price: "100.00", quantity: 10, stop: "90.00", target: "120.00", days_held: 1, last_close: "101.00", pnl: "10.00" }],
      pending: [{ symbol: "XYZ", quantity: 5, signal_date: "2026-12-16", ref_price: "50.00" }],
      trades: [{ symbol: "OLD", entry_date: "2026-12-01", exit_date: "2026-12-10", exit_kind: "stop", pnl: "-1500.00", r_multiple: -1.2 }],
      rejections: {},
    },
  ],
  "/api/paper/risk": [
    200,
    { as_of: "2027-02-01", holdings: 2, beta: 1.12, volatility: 0.21, var_95: 0.018, cvar_95: 0.027, pairs: [{ first: "TCS", second: "INFY", correlation: 0.86 }] },
  ],
  "/api/journal/fills": [200, []],
  "/api/ai/card": [
    200,
    {
      as_of: "2026-11-30",
      reasons: [{ symbol: "ABC", action: "buy", text: "Buy: momentum rank 1 of 300." }],
      checks: [
        {
          symbol: "ABC",
          verdict: "risk_flag",
          red_flags: ["pledge"],
          evidence_for: [],
          evidence_against: ["pledge up"],
          confidence: 0.6,
          summary: "Promoter pledge rose.",
          model: "ollama:qwen3:8b",
        },
      ],
    },
  ],
  "/api/ai/news/status": [200, { filings: 982712, scored: 220000, latest: "2026-12-13" }],
  "/api/ai/picks": [
    200,
    {
      as_of: "2026-11-30",
      regime: "bullish",
      model: "ollama:qwen3:8b",
      weight: 0.2,
      picks: [
        { symbol: "XYZ", conviction: 0.8, reasons_for: ["steady trend"], reasons_against: ["high volatility"], risks: ["results soon"], summary: "Strong and steady.",
          advice: { timing: "wait", timing_why: "results in 4 days", size: "smaller", size_why: "volatile", stop_idea: "a close below the 50-day average", hold_idea: "about a month" } },
      ],
    },
  ],
  "/api/ai/picks/scorecard": [
    200,
    {
      periods: [{ as_of: "2026-10-30", fill_day: "2026-11-02", exit_day: "2026-12-01", symbols: ["XYZ"], ret: 0.031, is_open: false, stocks: [{ symbol: "XYZ", buy_price: "100.00", sell_price: "103.10", ret: 0.031, weight: 1, example_shares: 1000, example_amount: "100000.00", exit_day: "2026-11-23", exit_reason: "hold", held: false, stop_price: "85.00", target_price: "130.00", hold_until: "2026-11-23" }] }],
      ai_total: 0.031,
      benchmark_total: 0.012,
      advice: [{ label: "timing: wait", count: 3, mean_return: -0.02, worst_return: -0.09 }],
    },
  ],
  "/api/ai/plan": [
    200,
    {
      as_of: "2026-11-30",
      regime: "bullish",
      model: "ollama:qwen3:8b",
      cash: 0.7,
      lines: [
        { symbol: "XYZ", entry: "next_open", weight: 0.3, stop_pct: 0.15, hold_weeks: 2, why: "steady trend" },
        { symbol: "PQR", entry: "skip", weight: 0, stop_pct: null, hold_weeks: null, why: "results in 3 days" },
      ],
    },
  ],
  "/api/ai/plan/scorecard": [
    200,
    {
      trades: [{ symbol: "XYZ", weight: 0.3, entry_day: "2026-11-02", exit_day: "2026-11-20", reason: "stop", ret: -0.16, entry_price: "100.00", exit_price: "84.00", stop_price: "80.00", hold_weeks: 2, hold_until: "2026-11-16", target_price: "120.00" }],
      total: -0.05,
      benchmark_total: 0.01,
      stopped: 1,
      target_hits: 0,
    },
  ],
  "/api/ai/swing": [404, { detail: "no AI swing plan yet" }],
  "/api/ai/swing/scorecard": [200, { trades: [], total: null, benchmark_total: null, stopped: 0, target_hits: 0 }],
  "/api/live/status": [
    200,
    { running: false, reason: "off: no Upstox token", market_open: false, last_poll: null, last_error: null, watching: 0 },
  ],
  "/api/live/book": [
    200,
    {
      lanes: [
        { name: "Live v2 card (paper)", cash: "100000", equity: "100000", total: 0, fills: 0, positions: [], trades: [] },
        { name: "Live AI swing (paper)", cash: "100000", equity: "100000", total: 0, fills: 0, positions: [], trades: [] },
      ],
    },
  ],
  "/api/lanes/compare": [
    200,
    {
      lanes: [
        { name: "Momentum v2 (paper)", has_data: false, total: null, benchmark_total: null, max_drawdown: null, trades: 0, win_rate: null, days: 0, too_early: true },
        { name: "AI pick list", has_data: true, total: 0.04, benchmark_total: 0.02, max_drawdown: 0.03, trades: 4, win_rate: 0.5, days: 45, too_early: true },
      ],
    },
  ],
  "/api/alerts": [
    200,
    [{ day: "2026-12-11", kind: "holding_crash", symbol: "ABC", urgency: "urgent", text: "ABC fell 12%." }],
  ],
};

function renderApp(hang: string[] = []) {
  vi.stubGlobal("fetch", async (url: string) => {
    if (hang.includes(url.split("?")[0] ?? "")) return new Promise<Response>(() => {}); // never answers
    const [status, body] = RESPONSES[url.split("?")[0] ?? ""] ?? [500, {}];
    return new Response(JSON.stringify(body), { status });
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

test("the tab is kept in the URL and a link opens that tab", async () => {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "All trades" }));
  expect(window.location.search).toBe("?tab=all");
  expect(await screen.findByText("How to read this page")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Today" }));
  expect(window.location.search).toBe("");
});

test("an unknown tab in the URL falls back to Today", () => {
  window.history.replaceState(null, "", "/?tab=nope");
  renderApp();
  expect(screen.getByRole("button", { name: "Today" })).toHaveAttribute("aria-current", "page");
});

test("today page shows regime and the pending card", async () => {
  renderApp();
  expect(await screen.findByText("bullish", { selector: "strong" })).toBeInTheDocument();
  expect(await screen.findByText(/ABC × 10/)).toBeInTheDocument();
  expect(await screen.findByText("URGENT")).toBeInTheDocument();
  expect(screen.getByText("ABC fell 12%.")).toBeInTheDocument();
  expect(await screen.findByText("RISK FLAG")).toBeInTheDocument();
  expect(screen.getByText("Buy: momentum rank 1 of 300.")).toBeInTheDocument();
  expect(await screen.findByText(/weaker than sector peers on: ROE/)).toBeInTheDocument();
  expect(screen.getByText(/shadow mode: changes nothing/)).toBeInTheDocument();
  expect(await screen.findByText(/9,82,712 NSE filings/)).toBeInTheDocument();
});

test("a 404 is an empty state, not an error", async () => {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Portfolio" }));
  expect(await screen.findByText(/No paper account yet/)).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("health and performance pages render", async () => {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "System health" }));
  expect(await screen.findByText("OK")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Performance" }));
  expect(await screen.findByText(/Not enough paper history/)).toBeInTheDocument();
});

test("AI picks page shows the untested banner, picks and scorecard", async () => {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "AI picks" }));
  expect(screen.getByText(/Untested AI stock suggestions/)).toBeInTheDocument();
  expect(screen.getByText("Untested AI suggestions.")).toBeInTheDocument();
  expect(await screen.findByText("XYZ", { selector: "h3" })).toBeInTheDocument();
  expect(screen.getByRole("meter", { name: "Conviction" })).toHaveAttribute("aria-valuenow", "80");
  expect(screen.getByText("high volatility")).toBeInTheDocument();
  expect(await screen.findByText("+1.2%")).toBeInTheDocument();
  expect(screen.getAllByText("+3.1%").length).toBeGreaterThan(0);
  expect(screen.getByText("AI advice (your plan is unchanged)")).toBeInTheDocument();
  expect(screen.getByText("Wait")).toBeInTheDocument();
  expect(screen.getByText("a close below the 50-day average")).toBeInTheDocument();
  expect(screen.getByText("timing: wait")).toBeInTheDocument();
  expect(screen.getByText("-9.0%")).toBeInTheDocument();
  expect(await screen.findByText("results in 3 days")).toBeInTheDocument();
  expect(screen.getByText("Next open")).toBeInTheDocument();
  expect(screen.getByText("2 wk")).toBeInTheDocument();
  expect(await screen.findByText("stop hit")).toBeInTheDocument();
  expect(screen.getByText("-16.0%")).toBeInTheDocument();
  expect(await screen.findByText("Momentum v2 (paper)")).toBeInTheDocument();
  expect(screen.getByText("nothing yet")).toBeInTheDocument();
  expect(screen.getAllByText("too early").length).toBeGreaterThan(0);
});

test("API down shows an alert", async () => {
  vi.stubGlobal("fetch", async () => new Response("{}", { status: 500 }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Journal" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Is the API running");
});

const BOOK = {
  kind: "paper",
  as_of: "2027-02-10",
  budget: "100000.00",
  cash: "52300.00",
  invested: "49200.00",
  equity: "101500.00",
  used_pct: 0.492,
  return_pct: 0.015,
  total_pnl: "650.00",
  unrealised_pnl: "1190.00",
  costs_estimated: false,
  holdings: [
    {
      symbol: "INFY",
      quantity: 40,
      buy_date: "2027-01-01",
      buy_price: "1200.00",
      last_price: "1230.0",
      value: "49200.00",
      pnl: "1190.00",
      pnl_pct: 0.0248,
      weight: 0.485,
      days_held: 40,
    },
  ],
  closed: [
    {
      symbol: "TCS",
      quantity: 5,
      buy_date: "2027-01-01",
      buy_price: "3000.00",
      sell_date: "2027-02-01",
      sell_price: "2900.00",
      days_held: 31,
      costs: "40.00",
      pnl: "-540.00",
      pnl_pct: -0.036,
      won: false,
    },
  ],
  summary: { trades: 1, wins: 0, losses: 1, win_rate: 0, realised_pnl: "-540.00", costs: "40.00", best: null, worst: null },
  fills: [
    { fill_date: "2027-02-01", card_date: "2027-01-29", symbol: "TCS", side: "sell", quantity: 5, price: "2900.00", value: "14500.00", costs: "22.00" },
  ],
};

test("portfolio shows budget used and holdings; trades show cards", async () => {
  RESPONSES["/api/paper/book"] = [200, BOOK];
  try {
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Portfolio" }));
    expect(await screen.findByRole("meter", { name: "Budget used" })).toHaveAttribute("aria-valuenow", "49");
    expect(screen.getByText("49% used")).toBeInTheDocument();
    expect(await screen.findByText("TCS and INFY: 0.86")).toBeInTheDocument();
    expect(screen.getByText("1.12")).toBeInTheDocument();
    expect(screen.getByText("40 shares · since 1 Jan 2027 · 40 days")).toBeInTheDocument();
    expect(screen.getAllByText("+₹1,190").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Trades" }));
    expect(
      await screen.findByLabelText(/Bought 5 TCS on 1 Jan 2027 at ₹3,000.00, sold on 1 Feb 2027 at ₹2,900.00/),
    ).toBeInTheDocument();
    expect(screen.getAllByText("−₹540").length).toBeGreaterThan(0);
    expect(screen.getByText("Every buy and sell · 1")).toBeInTheDocument();
  } finally {
    RESPONSES["/api/paper/book"] = [404, { detail: "no paper account" }];
  }
});

test("the Real switch loads real fills and explains a bad history", async () => {
  RESPONSES["/api/real/book"] = [409, { detail: "real fills do not add up: sell of 5 ABC without enough bought" }];
  try {
    localStorage.clear();
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Portfolio" }));
    fireEvent.click(await screen.findByRole("radio", { name: "Real" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/sell of 5 ABC without enough bought/);
    expect(localStorage.getItem("swing-edge.book")).toBe("real");
  } finally {
    delete RESPONSES["/api/real/book"];
    localStorage.clear();
  }
});

test("v3 page says it failed its gate, shows the card, and offers the switch", async () => {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "v3 chance" }));
  expect(screen.getByText(/failed its backtest gate/)).toBeInTheDocument();
  expect(await screen.findByText("XYZ")).toBeInTheDocument();
  expect(screen.getByText("stop hit")).toBeInTheDocument();
  expect(screen.getByText("OFF")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Start new buys" })).toBeInTheDocument();
});

test("live page shows the watch is off, the lanes, and that no orders are placed", async () => {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Live" }));
  expect(await screen.findByText("off: no Upstox token")).toBeInTheDocument();
  expect(await screen.findByText("Live v2 card (paper)")).toBeInTheDocument();
  expect(screen.getByText("Live AI swing (paper)")).toBeInTheDocument();
  expect(screen.getAllByText("Nothing held yet.")).toHaveLength(2);
  expect(screen.getByText(/No orders are ever placed/)).toBeInTheDocument();
});

test("ask AI now button is on the AI picks page and says paper only", async () => {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "AI picks" }));
  expect(await screen.findByRole("button", { name: "Ask AI now" })).toBeInTheDocument();
  expect(await screen.findByText(/No AI swing plan yet/)).toBeInTheDocument();
});

test("All trades shows the rows that arrived while a slow strategy is still loading", async () => {
  renderApp(["/api/ai/swing/scorecard"]);
  fireEvent.click(screen.getByRole("button", { name: "All trades" }));
  expect(await screen.findByText(/Still loading 1 of 6 strategies/)).toBeInTheDocument();
  expect((await screen.findAllByText("XYZ")).length).toBeGreaterThan(0); // the AI picks row is already there
  expect(screen.queryByText("Loading…")).not.toBeInTheDocument();
});
