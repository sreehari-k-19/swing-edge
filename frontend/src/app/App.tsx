import { useState } from "react";
import { HealthPage } from "../features/system-health/HealthPage";
import { JournalPage } from "../features/journal/JournalPage";
import { PerformancePage } from "../features/performance/PerformancePage";
import { PortfolioPage } from "../features/portfolio/PortfolioPage";
import { TodayPage } from "../features/today/TodayPage";

const TABS = [
  { id: "today", label: "Today", page: TodayPage },
  { id: "portfolio", label: "Portfolio", page: PortfolioPage },
  { id: "performance", label: "Performance", page: PerformancePage },
  { id: "journal", label: "Journal", page: JournalPage },
  { id: "health", label: "System health", page: HealthPage },
] as const;

export function App() {
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("today");
  const Page = TABS.find((t) => t.id === tab)?.page ?? TodayPage;
  return (
    <div className="mx-auto max-w-5xl p-4">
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
      <main>
        <Page />
      </main>
    </div>
  );
}
