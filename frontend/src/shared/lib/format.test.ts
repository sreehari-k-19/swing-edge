import { day, pct, price, rebase, rupees, shares, signedRupees, tone } from "./format";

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

test("price keeps paise", () => {
  expect(price("1189.2")).toBe("₹1,189.20");
});

test("signedRupees shows + or − and no sign for zero", () => {
  expect(signedRupees("1150.00")).toBe("+₹1,150");
  expect(signedRupees("-72.40")).toBe("−₹72");
  expect(signedRupees("0")).toBe("₹0");
});

test("tone colours gains and losses", () => {
  expect(tone("10")).toBe("text-[var(--good)]");
  expect(tone(-0.1)).toBe("text-[var(--critical)]");
  expect(tone("0.00")).toBe("");
});

test("day reads as a short date", () => {
  expect(day("2027-01-04")).toBe("4 Jan 2027");
});

test("shares is singular for one", () => {
  expect(shares(1)).toBe("1 share");
  expect(shares(4)).toBe("4 shares");
});
