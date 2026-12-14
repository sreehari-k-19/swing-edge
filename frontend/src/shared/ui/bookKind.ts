import { createContext, useContext } from "react";

export type BookKind = "paper" | "real";

export const BOOK_KEY = "swing-edge.book";

export const BookContext = createContext<{ kind: BookKind; setKind: (k: BookKind) => void }>({
  kind: "paper",
  setKind: () => undefined,
});

/** Paper or Real, as chosen with the switch. */
export const useBookKind = () => useContext(BookContext);
