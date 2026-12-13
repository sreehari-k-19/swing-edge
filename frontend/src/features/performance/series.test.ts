import { buildRows } from "./series";

test("aligns Nifty to paper days, carries a missing day, rebases both to 100", () => {
  const rows = buildRows(
    [
      { day: "2026-12-01", equity: "100000.00" },
      { day: "2026-12-02", equity: "110000.00" },
      { day: "2026-12-03", equity: "105000.00" },
    ],
    [
      { day: "2026-12-01", close: 20000 },
      { day: "2026-12-03", close: 21000 },
    ],
  );
  const expected = [
    [100, 100],
    [110, 100],
    [105, 105],
  ];
  rows.forEach((r, i) => {
    expect(r.paper).toBeCloseTo(expected[i]?.[0] ?? Number.NaN);
    expect(r.nifty).toBeCloseTo(expected[i]?.[1] ?? Number.NaN);
  });
});

test("no index data gives null Nifty values", () => {
  const rows = buildRows([{ day: "2026-12-01", equity: "1" }], []);
  expect(rows[0]?.nifty).toBeNull();
});
