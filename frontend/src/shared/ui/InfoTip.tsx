import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";

const WIDTH = 288; // px, matches w-72
const MARGIN = 8;

/** A small ⓘ button with a plain-words tooltip. Opens on hover, focus or click; Esc closes it. */
export function InfoTip({ label, children }: { label: string; children: ReactNode }) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const [hover, setHover] = useState(false);
  const [focus, setFocus] = useState(false);
  const [pinned, setPinned] = useState(false);
  const tip = useRef<HTMLSpanElement>(null);
  const [pos, setPos] = useState({ top: 0, left: 0 });
  const open = hover || focus || pinned;
  const width = Math.min(WIDTH, window.innerWidth - 2 * MARGIN); // never wider than the screen

  // Place it under the button, or above it when there is no room below; keep it on screen.
  useLayoutEffect(() => {
    if (!open || !button.current) return;
    const rect = button.current.getBoundingClientRect();
    const height = tip.current?.offsetHeight ?? 0;
    const left = Math.min(Math.max(MARGIN, rect.left), window.innerWidth - width - MARGIN);
    const below = rect.bottom + 6;
    const fits = below + height + MARGIN <= window.innerHeight;
    setPos({ top: fits ? below : Math.max(MARGIN, rect.top - 6 - height), left });
  }, [open, width]);

  useEffect(() => {
    if (!open) return;
    const close = () => setPinned(false);
    window.addEventListener("scroll", close, true);
    return () => window.removeEventListener("scroll", close, true);
  }, [open]);

  return (
    <span className="relative ml-1 inline-flex align-middle">
      <button
        ref={button}
        type="button"
        aria-label={`About: ${label}`}
        aria-describedby={open ? id : undefined}
        aria-expanded={open}
        onMouseEnter={() => setHover(true)}
        onMouseLeave={() => setHover(false)}
        onFocus={() => setFocus(true)}
        onBlur={() => {
          setFocus(false);
          setPinned(false);
        }}
        onClick={() => setPinned((p) => !p)}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            setHover(false);
            setFocus(false);
            setPinned(false);
          }
        }}
        className="inline-flex h-4 w-4 items-center justify-center rounded-full border border-[var(--text-secondary)] text-[10px] font-semibold leading-none text-[var(--text-secondary)] hover:text-[var(--text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--series-1)]"
      >
        i
      </button>
      {open ? (
        <span
          id={id}
          ref={tip}
          role="tooltip"
          style={{ position: "fixed", top: pos.top, left: pos.left, width }}
          className="z-50 block whitespace-normal break-words rounded-lg border border-[var(--grid)] bg-[var(--surface-2)] p-3 text-left text-xs font-normal normal-case leading-relaxed tracking-normal text-[var(--text-primary)] shadow-lg"
        >
          {children}
        </span>
      ) : null}
    </span>
  );
}
