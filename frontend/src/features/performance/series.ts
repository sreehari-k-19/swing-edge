import type { EquityPoint, IndexPoint } from "../../shared/api/client";
import { rebase } from "../../shared/lib/format";

export interface Row {
  day: string;
  paper: number;
  nifty: number | null;
}

/** Paper equity and Nifty 200 on the paper's days, both rebased to 100 (one shared axis). */
export function buildRows(equity: EquityPoint[], index: IndexPoint[]): Row[] {
  const closes = new Map(index.map((p) => [p.day, p.close]));
  let last: number | null = null;
  const aligned = equity.map((e) => {
    const close = closes.get(e.day);
    if (close !== undefined) last = close;
    return last; // carry the last close over a day the index did not print
  });
  const paper = rebase(equity.map((e) => Number(e.equity)));
  const firstNifty = aligned.find((v): v is number => v !== null);
  return equity.map((e, i) => {
    const n = aligned[i] ?? null;
    return {
      day: e.day,
      paper: paper[i] ?? Number.NaN,
      nifty: n === null || firstNifty === undefined ? null : (n / firstNifty) * 100,
    };
  });
}
