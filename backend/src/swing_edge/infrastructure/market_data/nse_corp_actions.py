"""NSE corporate actions (public JSON endpoint, no session needed): splits and bonuses only.

One request per calendar year. Past years are cached forever; the current year is
cached per day, so it is fetched at most once a day.
"""

import json
import re
from datetime import date, datetime

from swing_edge.core.clock import Clock, market_date
from swing_edge.core.errors import DataSourceError, InvalidModelError
from swing_edge.core.log import get_logger
from swing_edge.domain.market.adjustment import ActionKind, CorporateAction
from swing_edge.infrastructure.market_data.http import FileFetcher
from swing_edge.infrastructure.market_data.raw_cache import RawCache

KIND = "nse_corp_actions"
SOURCE = "nse"
_API = "https://www.nseindia.in/api/corporates-corporateActions"

# "Bonus 1:1", "Bonus 3 : 2", "Bonus - 1:2". Not "Bonus NCRPS 1:1" or "Bonus Debentures"
# (preference shares and debentures are not equity).
_BONUS = re.compile(r"\bbonus\s*[-:]?\s*(\d+)\s*:\s*(\d+)", re.IGNORECASE)
# Face-value changes such as: Face Value Split (Sub-Division) - From Rs 10/- Per Share
# To Re 1/- Per Share. Typos like "Valus" included; consolidations give a ratio below 1.
_FACE_VALUE = re.compile(
    r"(?:split|sub-?division|consolidat\w*).*?(?:from\s+)?r[es]\.?\s*([\d.]+)"
    r".*?to\s+r[es]\.?\s*([\d.]+)",
    re.IGNORECASE,
)

_PART_SEPARATOR = re.compile(r"\s+/\s+")

log = get_logger(__name__)


def corp_actions_url(year: int) -> str:
    return f"{_API}?index=equities&from_date=01-01-{year}&to_date=31-12-{year}"


def parse_subject(subject: str) -> list[tuple[ActionKind, float]]:
    """Split/bonus parts of one subject line, as (kind, shares-after / shares-before)."""
    found: list[tuple[ActionKind, float]] = []
    # Parts are joined by " / "; a bare "/" also appears inside amounts like "Rs 10/-".
    for part in _PART_SEPARATOR.split(subject):
        if (bonus := _BONUS.search(part)) is not None:
            new, held = int(bonus.group(1)), int(bonus.group(2))
            if new > 0 and held > 0:
                found.append((ActionKind.BONUS, (new + held) / held))
        elif (fv := _FACE_VALUE.search(part)) is not None:
            old_fv, new_fv = float(fv.group(1)), float(fv.group(2))
            if old_fv > 0 and new_fv > 0 and old_fv != new_fv:
                found.append((ActionKind.SPLIT, old_fv / new_fv))
    return found


def parse_corp_actions(raw: bytes) -> list[CorporateAction]:
    """One action per (symbol, ex-date); a bonus and a split on the same day multiply."""
    try:
        rows = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DataSourceError("corporate actions: not JSON") from exc
    if not isinstance(rows, list):
        raise DataSourceError("corporate actions: expected a JSON list")

    merged: dict[tuple[str, date], tuple[ActionKind, float]] = {}
    for row in rows:
        parts = parse_subject(str(row.get("subject", "")))
        if not parts:
            continue
        symbol = str(row.get("symbol", "")).strip()
        ex_date = datetime.strptime(str(row["exDate"]).strip(), "%d-%b-%Y").date()  # noqa: DTZ007
        for kind, ratio in parts:
            key = (symbol, ex_date)
            if key in merged:
                old_kind, old_ratio = merged[key]
                merged[key] = (kind if kind == old_kind else ActionKind.SPLIT, ratio * old_ratio)
            else:
                merged[key] = (kind, ratio)

    actions = []
    for (symbol, ex_date), (kind, ratio) in sorted(merged.items()):
        try:
            actions.append(CorporateAction(symbol, ex_date, kind, ratio, SOURCE))
        except InvalidModelError as exc:
            log.warning("corp_action_skipped", symbol=symbol, ex_date=str(ex_date), error=str(exc))
    return actions


class NseCorporateActionSource:
    """`ExchangeActionSource` backed by NSE, cached per year."""

    def __init__(self, fetcher: FileFetcher, cache: RawCache, clock: Clock) -> None:
        self._fetcher = fetcher
        self._cache = cache
        self._clock = clock

    def actions_between(self, start: date, end: date) -> list[CorporateAction]:
        actions: list[CorporateAction] = []
        for year in range(start.year, end.year + 1):
            actions += [
                a for a in parse_corp_actions(self._year(year)) if start <= a.ex_date <= end
            ]
        return actions

    def _year(self, year: int) -> bytes:
        today = market_date(self._clock.now())
        # A year is final only once it is over; until then, key the cache by today.
        suffix = ".json" if year < today.year else f".asof{today:%Y%m%d}.json"
        key = date(year, 1, 1)
        if (cached := self._cache.read(KIND, key, suffix)) is not None:
            return cached
        data = self._fetcher.get(corp_actions_url(year))
        if data is None:
            raise DataSourceError(f"corporate actions for {year}: not found")
        self._cache.write(KIND, key, suffix, data)
        return data
