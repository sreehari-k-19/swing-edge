"""NSE FII/DII (public JSON, latest day) and bulk/block deals (daily archive CSV, latest day)."""

import csv
import io
import json
from datetime import datetime

from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.domain.market.flows import Deal, DealKind, DealSide, FiiDiiFlow, FlowCategory
from swing_edge.infrastructure.market_data.http import FileFetcher

FII_DII_URL = "https://www.nseindia.in/api/fiidiiTradeReact"
DEAL_URLS = {
    DealKind.BULK: "https://nsearchives.nseindia.com/content/equities/bulk.csv",
    DealKind.BLOCK: "https://nsearchives.nseindia.com/content/equities/block.csv",
}
_CATEGORY = {"DII": FlowCategory.DII, "FII/FPI": FlowCategory.FII, "FII": FlowCategory.FII}


def parse_fii_dii(raw: bytes) -> list[FiiDiiFlow]:
    try:
        rows = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DataSourceError("FII/DII: not JSON") from exc
    flows = []
    for row in rows if isinstance(rows, list) else []:
        category = _CATEGORY.get(str(row.get("category", "")).strip())
        if category is None:
            continue
        try:
            flows.append(
                FiiDiiFlow(
                    datetime.strptime(str(row["date"]), "%d-%b-%Y").date(),  # noqa: DTZ007
                    category,
                    float(row["buyValue"]),
                    float(row["sellValue"]),
                    float(row["netValue"]),
                )
            )
        except (KeyError, ValueError, InvalidModelError) as exc:
            raise DataSourceError(f"FII/DII: bad row {row}: {exc}") from exc
    return flows


def parse_deals(raw: bytes, kind: DealKind) -> list[Deal]:
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    deals = []
    for row in reader:
        clean = {k.strip(): (v or "").strip() for k, v in row.items() if k}
        try:
            deals.append(
                Deal(
                    trade_date=datetime.strptime(clean["Date"], "%d-%b-%Y").date(),  # noqa: DTZ007
                    symbol=clean["Symbol"].upper(),
                    kind=kind,
                    client=clean["Client Name"],
                    side=DealSide(clean["Buy/Sell"].lower()),
                    quantity=int(clean["Quantity Traded"].replace(",", "")),
                    price=float(clean["Trade Price / Wght. Avg. Price"].replace(",", "")),
                )
            )
        except (KeyError, ValueError, InvalidModelError):
            continue
    return deals


class NseFlowSource:
    """Latest FII/DII totals and today's bulk/block deals."""

    def __init__(self, fetcher: FileFetcher) -> None:
        self._fetcher = fetcher

    def fii_dii(self) -> list[FiiDiiFlow]:
        raw = self._fetcher.get(FII_DII_URL)
        if raw is None:
            raise DataSourceError("FII/DII: not found")
        return parse_fii_dii(raw)

    def deals(self) -> list[Deal]:
        out: list[Deal] = []
        for kind, url in DEAL_URLS.items():
            raw = self._fetcher.get(url)
            if raw is not None:
                out += parse_deals(raw, kind)
        return out
