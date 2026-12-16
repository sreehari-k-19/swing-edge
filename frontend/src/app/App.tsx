import { useEffect, useState } from "react";
import { readParam, withParams, writeSearch } from "../shared/lib/urlState";
import { AllTradesPage } from "../features/all-trades/AllTradesPage";
import { AiPicksPage } from "../features/ai-picks/AiPicksPage";
import { HealthPage } from "../features/system-health/HealthPage";
import { JournalPage } from "../features/journal/JournalPage";
import { PerformancePage } from "../features/performance/PerformancePage";
import { PortfolioPage } from "../features/portfolio/PortfolioPage";
import { LivePage } from "../features/live/LivePage";
import { V3Page } from "../features/v3/V3Page";
import { TodayPage } from "../features/today/TodayPage";
import { TradesPage } from "../features/trades/TradesPage";
import { BookProvider } from "../shared/ui/BookSwitch";

// Each page says in one line what it shows, so the dashboard reads without a manual.
const TABS = [
  { id: "today", label: "Today", hint: "Market mood, this month's card with reasons, AI news check and alerts.", page: TodayPage },
  { id: "picks", label: "AI picks", hint: "Untested AI stock suggestions and the AI full plan, for you to check, with paper scorecards.", page: AiPicksPage },
  { id: "portfolio", label: "Portfolio", hint: "Budget, how much is invested, and each stock's buy price, today's price and profit or loss. Switch Paper / Real at the top.", page: PortfolioPage },
  { id: "trades", label: "Trades", hint: "Each finished trade (bought → sold, profit or loss) and every buy and sell. Switch Paper / Real at the top.", page: TradesPage },
  { id: "all", label: "All trades", hint: "Every paper trade of every strategy in one list, with filters for strategy, type, open or closed, win or loss and stock.", page: AllTradesPage },
  { id: "v3", label: "v3 chance", hint: "Research lane: trades on a chance (breakout or pullback). Failed its backtest, paper only. Suggestions, never orders.", page: V3Page },
  { id: "live", label: "Live", hint: "Live paper watch while the server runs: waiting cards and AI swing plans filled at the live price. Paper only, never orders.", page: LivePage },
  { id: "performance", label: "Performance", hint: "Paper results against Nifty 200 over time.", page: PerformancePage },
  { id: "journal", label: "Journal", hint: "Trades you logged by hand.", page: JournalPage },
  { id: "health", label: "System health", hint: "Did tonight's data steps run? OK, blocked or failed.", page: HealthPage },
] as const;

type TabId = (typeof TABS)[number]["id"];

/** The tab named in ?tab=, or Today when it is missing or unknown. */
function tabFromSearch(search: string): TabId {
  const wanted = readParam(search, "tab");
  return TABS.find((t) => t.id === wanted)?.id ?? "today";
}

export function App() {
  const [tab, setTabState] = useState<TabId>(() => tabFromSearch(window.location.search));
  // Changing tab keeps the back button working and drops the old page's filters.
  const setTab = (id: TabId) => {
    setTabState(id);
    writeSearch(withParams("", { tab: id === "today" ? null : id }), "push");
  };
  useEffect(() => {
    const onBack = () => setTabState(tabFromSearch(window.location.search));
    window.addEventListener("popstate", onBack);
    return () => window.removeEventListener("popstate", onBack);
  }, []);
  const current = TABS.find((t) => t.id === tab) ?? TABS[0];
  const Page = current.page;
  return (
    <BookProvider>
    <div className="mx-auto max-w-[1600px] p-4 md:px-8">
      <header className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-xl font-bold">Swing Edge</h1>
        <p className="text-xs text-[var(--text-secondary)]">Momentum v2 · paper trading · not financial advice</p>
      </header>
      <nav className="mb-4 flex flex-wrap gap-2" aria-label="Pages">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-current={tab === t.id ? "page" : undefined}
            onClick={() => setTab(t.id)}
            className={`rounded px-3 py-1 text-sm ${
              tab === t.id ? "bg-[var(--series-1)] text-white" : "border border-[var(--grid)] bg-[var(--surface-1)]"
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>
      <p className="mb-4 text-sm text-[var(--text-secondary)]">{current.hint}</p>
      <main>
        <Page />
      </main>
    </div>
    </BookProvider>
  );
}
