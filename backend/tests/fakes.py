"""In-memory fakes of the storage ports, for fast use-case tests."""

from collections.abc import Iterable, Sequence
from datetime import date

import pandas as pd

from swing_edge.domain.alerts.rules import Alert
from swing_edge.domain.market.adjustment import CorporateAction, FactorSegment
from swing_edge.domain.market.models import Candle, IndexBar


class MemoryPrices:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, date], Candle] = {}
        self.segments: dict[str, list[FactorSegment]] = {}

    def upsert_candles(self, candles: Iterable[Candle]) -> int:
        batch = list(candles)
        self.rows.update({(c.symbol, c.trade_date): c for c in batch})
        return len(batch)

    def get_candles(
        self, symbol: str, start: date, end: date, *, adjusted: bool = False
    ) -> list[Candle]:
        # Adjustment factors are not modelled here: adjusted reads return raw candles.
        return sorted(
            (c for (s, d), c in self.rows.items() if s == symbol and start <= d <= end),
            key=lambda c: c.trade_date,
        )

    def symbols(self) -> list[str]:
        return sorted({s for (s, _) in self.rows})

    def closes_on(self, day: date, *, adjusted: bool = False) -> dict[str, float]:
        # Adjustment factors are not modelled here; adjusted reads return raw closes.
        return {s: c.close for (s, d), c in self.rows.items() if d == day}

    def previous_trade_date(self, day: date) -> date | None:
        return max((d for (_, d) in self.rows if d < day), default=None)

    def load_frame(self, start: date, end: date) -> pd.DataFrame:
        rows = [
            (c.symbol, c.trade_date, c.close, c.turnover)
            for c in self.rows.values()
            if start <= c.trade_date <= end
        ]
        return pd.DataFrame(rows, columns=["symbol", "trade_date", "close", "turnover"])

    def liquid_symbols(self, min_avg_turnover: float, window_days: int) -> list[str]:
        # Simplified: any single day at or above the threshold.
        return sorted(
            {c.symbol for c in self.rows.values() if (c.turnover or 0) >= min_avg_turnover}
        )

    def apply_adjustment(self, symbol: str, segments: Sequence[FactorSegment]) -> None:
        self.segments[symbol] = list(segments)

    def trade_dates(self, start: date, end: date) -> set[date]:
        return {d for (_, d) in self.rows if start <= d <= end}

    def latest_trade_date(self) -> date | None:
        return max((d for (_, d) in self.rows), default=None)


class MemoryActions:
    def __init__(self) -> None:
        self.by_symbol: dict[str, list[CorporateAction]] = {}

    def replace_for_symbol(self, symbol: str, actions: Sequence[CorporateAction]) -> None:
        self.by_symbol[symbol] = list(actions)

    def actions_for(self, symbol: str) -> list[CorporateAction]:
        return sorted(self.by_symbol.get(symbol, []), key=lambda a: a.ex_date)


class MemoryUniverse:
    def __init__(self) -> None:
        self.members: dict[date, list[str]] = {}

    def replace_range(self, start: date, end: date, members: pd.DataFrame) -> int:
        self.members = {d: m for d, m in self.members.items() if not start <= d <= end}
        for day, group in members.groupby("trade_date"):
            self.members[day] = sorted(group["symbol"])  # type: ignore[index]
        return len(members)

    def members_on(self, day: date) -> list[str]:
        return self.members.get(day, [])

    def members_between(self, start: date, end: date) -> dict[date, frozenset[str]]:
        return {d: frozenset(m) for d, m in self.members.items() if start <= d <= end}

    def daily_counts(self, start: date, end: date) -> dict[date, int]:
        return {d: len(m) for d, m in self.members.items() if start <= d <= end}


class MemoryIndices:
    def __init__(self, names_by_day: dict[date, set[str]] | None = None) -> None:
        self.names_by_day = names_by_day or {}
        self.bars: dict[tuple[str, date], IndexBar] = {}

    def upsert_bars(self, bars: Sequence[IndexBar]) -> int:
        for b in bars:
            self.bars[(b.index_name, b.trade_date)] = b
            self.names_by_day.setdefault(b.trade_date, set()).add(b.index_name)
        return len(bars)

    def get_bars(self, index_name: str, start: date, end: date) -> list[IndexBar]:
        return sorted(
            (b for (n, d), b in self.bars.items() if n == index_name and start <= d <= end),
            key=lambda b: b.trade_date,
        )

    def names_on(self, day: date) -> set[str]:
        return self.names_by_day.get(day, set())

    def trade_dates(self, start: date, end: date) -> set[date]:
        return {d for d in self.names_by_day if start <= d <= end}


class MemoryBans:
    def __init__(self, by_day: dict[date, set[str]] | None = None) -> None:
        self.by_day = by_day or {}

    def upsert_bans(self, entries: Sequence[object]) -> int:
        raise NotImplementedError

    def banned_on(self, day: date) -> set[str]:
        return self.by_day.get(day, set())

    def bans_between(self, start: date, end: date) -> dict[date, frozenset[str]]:
        return {d: frozenset(s) for d, s in self.by_day.items() if start <= d <= end}

    def trade_dates(self, start: date, end: date) -> set[date]:
        return set(self.by_day)


class MemoryEvents:
    def __init__(self, events: list[object] | None = None) -> None:
        self.events = events or []

    def replace_year(self, year: int, events: Sequence[object]) -> int:
        raise NotImplementedError

    def events_between(self, start: date, end: date) -> list[object]:
        return list(self.events)


class MemorySymbols:
    def __init__(self, isins: dict[str, str | None] | None = None) -> None:
        self.map = isins or {}

    def upsert_symbols(self, symbols: Sequence[object]) -> int:
        raise NotImplementedError

    def isins(self) -> dict[str, str | None]:
        return dict(self.map)


class MemorySurveillance:
    def __init__(self, by_day: dict[date, set[str]] | None = None) -> None:
        self.by_day = by_day or {}

    def replace_day(self, as_of: date, entries: Sequence[object]) -> int:
        raise NotImplementedError

    def symbols_on(self, day: date) -> set[str] | None:
        known = [d for d in self.by_day if d <= day]
        return set(self.by_day[max(known)]) if known else None


class MemoryAlertLog:
    def __init__(self) -> None:
        self.sent: list[Alert] = []

    def record(self, alerts: Sequence[Alert]) -> None:
        self.sent.extend(alerts)

    def last_sent(self, since: date) -> dict[tuple[str, str | None], tuple[date, int]]:
        out: dict[tuple[str, str | None], tuple[date, int]] = {}
        for a in sorted(self.sent, key=lambda a: a.day):
            if a.day >= since:
                out[a.key] = (a.day, a.level)
        return out

    def recent(self, since: date) -> list[Alert]:
        return sorted((a for a in self.sent if a.day >= since), key=lambda a: a.day, reverse=True)
