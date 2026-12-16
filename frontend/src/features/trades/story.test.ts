import { holdingStory, tradeStory } from "./story";

test("a winning trade reads as one sentence", () => {
  const text = tradeStory({
    symbol: "INFY",
    quantity: 4,
    buy_date: "2027-01-01",
    buy_price: "1200.00",
    sell_date: "2027-02-01",
    sell_price: "1300.00",
    days_held: 31,
    costs: "50.00",
    pnl: "350.00",
    pnl_pct: 0.0729,
    won: true,
    cost: "0",
  });
  expect(text).toBe(
    "Bought 4 INFY on 1 Jan 2027 at ₹1,200.00, sold on 1 Feb 2027 at ₹1,300.00 after 31 days: +₹350 (+7.3%) profit, after ₹50 costs.",
  );
});

test("a losing trade says loss", () => {
  const text = tradeStory({
    symbol: "TCS",
    quantity: 1,
    buy_date: "2027-01-01",
    buy_price: "3000",
    sell_date: "2027-01-05",
    sell_price: "2900",
    days_held: 4,
    costs: "20",
    pnl: "-120",
    pnl_pct: -0.04,
    won: false,
    cost: "0",
  });
  expect(text).toContain("−₹120 (-4.0%) loss");
});

test("a holding reads as one sentence", () => {
  const text = holdingStory({
    symbol: "INFY",
    quantity: 4,
    buy_date: "2027-01-01",
    buy_price: "1200",
    last_price: "1250.5",
    value: "5002",
    pnl: "190",
    pnl_pct: 0.0396,
    weight: 0.05,
    days_held: 10,
    cost: "4800",
  });
  expect(text).toBe(
    "Holding 4 INFY since 1 Jan 2027 (10 days), bought at ₹1,200.00, now ₹1,250.50: +₹190 (+4.0%).",
  );
});
