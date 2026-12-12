"""In-memory fakes of the storage ports, for fast use-case tests."""

from collections.abc import Iterable, Sequence
from datetime import date

from swing_edge.domain.market.adjustment import CorporateAction, FactorSegment
from swing_edge.domain.market.models import Candle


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
        if adjusted:
            raise NotImplementedError("adjusted reads are covered by the SQL integration tests")
        return sorted(
            (c for (s, d), c in self.rows.items() if s == symbol and start <= d <= end),
            key=lambda c: c.trade_date,
        )

    def symbols(self) -> list[str]:
        return sorted({s for (s, _) in self.rows})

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
