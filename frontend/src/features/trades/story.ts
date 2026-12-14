import type { ClosedTrade, Holding } from "../../shared/api/client";
import { day, pct, price, rupees, signedRupees } from "../../shared/lib/format";

/** One closed trade in plain words, from API values only (no money maths here). */
export function tradeStory(t: ClosedTrade): string {
  const result = t.won ? "profit" : "loss";
  return (
    `Bought ${t.quantity} ${t.symbol} on ${day(t.buy_date)} at ${price(t.buy_price)}, ` +
    `sold on ${day(t.sell_date)} at ${price(t.sell_price)} after ${t.days_held} days: ` +
    `${signedRupees(t.pnl)} (${pct(t.pnl_pct)}) ${result}, after ${rupees(t.costs)} costs.`
  );
}

/** One holding in plain words. */
export function holdingStory(h: Holding): string {
  return (
    `Holding ${h.quantity} ${h.symbol} since ${day(h.buy_date)} (${h.days_held} days), ` +
    `bought at ${price(h.buy_price)}, now ${price(h.last_price)}: ${signedRupees(h.pnl)} (${pct(h.pnl_pct)}).`
  );
}
