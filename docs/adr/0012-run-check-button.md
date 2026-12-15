# ADR 0012: "Run check now" button and run at login

Date: 2026-12-15 · Status: Accepted (user asked for it, 2026-12-15)

## Context
If the Mac is off at 18:30 the evening job is skipped. The user wants a dashboard button that
runs it. Until now the API was read-only.

## Decision
- One write action: `POST /run-check` starts `swing-edge daily` in its own process. It updates
  data, fills the paper account and sends alerts, exactly as the timer does. It places no
  broker orders; real trades stay suggestions.
- Guards: 127.0.0.1 only; a custom header (other web pages cannot send it without CORS,
  which is not allowed); trusted host names only (DNS rebinding); a file lock shared with the
  timer job, so only one run at a time.
- The launchd job also runs at login (`RunAtLoad`). Re-run `make schedule-install` to apply.
- A card whose first 9:15 open may have passed is marked "late" (a caution only).

## Not built
The v3 Start/Stop switch: v3 failed Gate v3, so there is nothing to start.
