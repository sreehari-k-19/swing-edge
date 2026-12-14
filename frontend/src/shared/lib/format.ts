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

const inrPaise = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** A share price, with paise. */
export function price(value: string | number): string {
  return inrPaise.format(Number(value));
}

/** Profit or loss with a clear sign: +₹1,150 / −₹72. */
export function signedRupees(value: string | number): string {
  const n = Number(value);
  const body = inr.format(Math.abs(n));
  if (Math.round(n) === 0) return body;
  return n > 0 ? `+${body}` : `−${body}`;
}

/** Text colour for a gain or loss (the sign is always in the text too, never colour alone). */
export function tone(value: string | number): string {
  const n = Number(value);
  if (n > 0) return "text-[var(--good)]";
  if (n < 0) return "text-[var(--critical)]";
  return "";
}

const dayFormat = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** "2027-01-04" -> "4 Jan 2027". */
export function day(iso: string): string {
  return dayFormat.format(new Date(`${iso}T00:00:00Z`));
}

/** "1 share", "4 shares". */
export function shares(n: number): string {
  return `${n} share${n === 1 ? "" : "s"}`;
}
