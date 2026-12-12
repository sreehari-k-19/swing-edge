# ADR 0002: Own NSE archive client instead of jugaad-data

Date: 2026-12-12 · Status: Accepted

## Context
The plan named `jugaad-data` for bhavcopy downloads. NSE changed the bhavcopy format on 2024-07-08 (old `cmDDMONYYYYbhav.csv` → UDiFF), and the old `archives.nseindia.com` paths now return 403. All needed history is still public on `nsearchives.nseindia.com` as plain files:

| Data | URL pattern | History |
|---|---|---|
| Bhavcopy (old) | `/content/historical/EQUITIES/YYYY/MON/cmDDMONYYYYbhav.csv.zip` | 2015 → 2024-07-05 |
| Bhavcopy (UDiFF) | `/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip` | 2024-07-05 → today |
| Delivery (MTO) | `archives.nseindia.com/archives/equities/mto/MTO_DDMMYYYY.DAT` | 2015 → today |
| All indices + India VIX | `/content/indices/ind_close_all_DDMMYYYY.csv` | 2015 → today |

## Decision
Use a small typed `httpx` client (`infrastructure/market_data/http.py`) with a browser user agent, a 1 request/second rate limit, retries with backoff, and a raw-file cache. Detect the bhavcopy format from the CSV header. Fetch only public files and public JSON endpoints that answer a plain request: no website session or cookie scraping.

## Consequences
- One less dependency; both formats are covered and tested.
- Every raw file is cached in `data/raw/`, so a full rebuild needs no network.
- Update 2026-12-12: `www.nseindia.com` now redirects to `www.nseindia.in`, and the corporate-actions JSON endpoint answers a plain request (no cookies), one call per year. It is used as the primary corporate-actions source (ADR 0003). Endpoints that need a session are still not used.
- Finding: NSE does **not** adjust `PREVCLOSE` on split or bonus ex-dates in UDiFF files (checked on RELIANCE's 1:1 bonus, 2024-10-28), so adjustment factors cannot come from bhavcopy alone.
