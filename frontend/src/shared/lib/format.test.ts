import { pct, rebase, rupees } from "./format";

test("rupees uses Indian grouping and no decimals", () => {
  expect(rupees("1000000.00")).toBe("₹10,00,000");
});

test("pct shows a sign", () => {
  expect(pct(0.1234)).toBe("+12.3%");
  expect(pct(-0.05)).toBe("-5.0%");
});

test("rebase starts at 100", () => {
  rebase([200, 220, 180]).forEach((v, i) => expect(v).toBeCloseTo([100, 110, 90][i] ?? Number.NaN));
  expect(rebase([0, 1]).every(Number.isNaN)).toBe(true);
});
