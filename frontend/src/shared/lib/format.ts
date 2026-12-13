const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

/** Money arrives as a decimal string from the API; format without float maths on the string. */
export function rupees(value: string | number): string {
  return inr.format(Number(value));
}

export function pct(value: number, digits = 1): string {
  const sign = value > 0 ? "+" : "";
  return `${sign}${(value * 100).toFixed(digits)}%`;
}

/** Rebase a series to 100 at its first point, so two series share one axis. */
export function rebase(values: number[]): number[] {
  const first = values[0];
  if (first === undefined || first === 0) return values.map(() => Number.NaN);
  return values.map((v) => (v / first) * 100);
}
