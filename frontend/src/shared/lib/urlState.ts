/** Small helpers to keep page state in the URL query string (?tab=all&status=open). */

/** One query parameter, or null when it is missing. */
export function readParam(search: string, name: string): string | null {
  return new URLSearchParams(search).get(name);
}

/** A new query string with these values; null or "" removes the parameter. */
export function withParams(search: string, updates: Record<string, string | null>): string {
  const params = new URLSearchParams(search);
  for (const [key, value] of Object.entries(updates)) {
    if (value === null || value === "") params.delete(key);
    else params.set(key, value);
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** Replace (no new history entry) or push the current URL's query string. */
export function writeSearch(search: string, mode: "replace" | "push" = "replace"): void {
  const url = `${window.location.pathname}${search}${window.location.hash}`;
  if (url === `${window.location.pathname}${window.location.search}${window.location.hash}`) return;
  if (mode === "push") window.history.pushState(null, "", url);
  else window.history.replaceState(null, "", url);
}
