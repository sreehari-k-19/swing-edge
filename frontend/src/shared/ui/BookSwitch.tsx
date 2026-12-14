import { useState, type ReactNode } from "react";
import { BOOK_KEY as KEY, BookContext, useBookKind, type BookKind } from "./bookKind";

function stored(): BookKind {
  try {
    return localStorage.getItem(KEY) === "real" ? "real" : "paper";
  } catch {
    return "paper";
  }
}

/** Paper or Real, shared by the Portfolio and Trades pages and remembered between visits. */
export function BookProvider({ children }: { children: ReactNode }) {
  const [kind, setState] = useState<BookKind>(stored);
  const setKind = (k: BookKind) => {
    setState(k);
    try {
      localStorage.setItem(KEY, k);
    } catch {
      // private mode: the choice just isn't remembered
    }
  };
  return <BookContext.Provider value={{ kind, setKind }}>{children}</BookContext.Provider>;
}

export function BookSwitch() {
  const { kind, setKind } = useBookKind();
  return (
    <div role="radiogroup" aria-label="Which money" className="inline-flex rounded-lg bg-[var(--surface-2)] p-1 text-sm">
      {(["paper", "real"] as const).map((k) => (
        <button
          key={k}
          type="button"
          role="radio"
          aria-checked={kind === k}
          onClick={() => setKind(k)}
          className={`rounded-md px-4 py-1.5 font-medium transition-colors ${
            kind === k ? "bg-[var(--surface-1)] shadow-sm" : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          {k === "paper" ? "Paper" : "Real"}
        </button>
      ))}
    </div>
  );
}
