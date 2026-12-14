/** A ratio against a limit (dataviz: meter). Same-ramp track; the figure is always in text too. */
export function Meter({ value, label, thin = false }: { value: number; label: string; thin?: boolean }) {
  const clamped = Math.max(0, Math.min(1, value));
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(clamped * 100)}
      title={`${label}: ${Math.round(clamped * 100)}%`}
      className={`w-full overflow-hidden rounded-full bg-[var(--series-1-track)] ${thin ? "h-1.5" : "h-3"}`}
    >
      <div className="h-full rounded-full bg-[var(--series-1)]" style={{ width: `${clamped * 100}%` }} />
    </div>
  );
}
