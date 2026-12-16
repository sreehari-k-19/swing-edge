"""Paper simulator for AI full plans (ADR 0009 option C). Pure.

Each plan fills at the next open: every "next_open" line buys its weight of the current
portfolio value (at most the cash left), after buy costs. A stop is a fixed level below
the actual fill; a close under it sells at the next open (a gap fills at that open).
A position is sold at the open of the first trading day on or after `hold_weeks` weeks from
its fill (ADR 0016: the hold is 2 to 3 weeks). Positions still held are marked at the latest
close. Values start at 1.0.

Swing mode (`swing=True`, ADR 0014): plans can come on any day, at most `SWING_MAX_OPEN`
positions are open, and a stock stopped out is not bought again for `SWING_COOLDOWN_DAYS` days.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

import pandas as pd

from swing_edge.domain.ai.plan import MIN_HOLD_WEEKS, PROFIT_TARGET_R, AiPlan

SWING_MAX_OPEN = 5  # ADR 0014
SWING_COOLDOWN_DAYS = 30  # ADR 0014


class ExitReason(StrEnum):
    HOLD = "hold"  # hold period over, sold at a plan fill
    STOP = "stop"  # stop hit, sold at the next open
    TARGET = "target"  # a close at or above the profit target, sold at the next open (ADR 0016)
    OPEN = "open"  # still held, marked at the latest close


@dataclass(frozen=True, slots=True)
class PlanTrade:
    symbol: str
    plan_as_of: date
    weight: float
    entry_day: date
    entry_price: float
    exit_day: date
    exit_price: float
    reason: ExitReason
    stop_price: float | None = None  # the fixed stop level set at the fill
    target_price: float | None = None  # the profit target by formula (ADR 0016)
    hold_weeks: int = 2  # the AI's hold time for this stock

    @property
    def ret(self) -> float:
        """Price return before costs."""
        return self.exit_price / self.entry_price - 1


@dataclass(slots=True)
class _Position:
    line_weight: float
    plan_as_of: date
    hold_weeks: int
    entry_day: date
    entry_price: float
    units: float
    stop_level: float
    target_level: float


def simulate_plans(
    plans: Sequence[AiPlan],
    opens: pd.DataFrame,
    closes: pd.DataFrame,
    days: Sequence[date],
    *,
    buy_rate: float,
    sell_rate: float,
    swing: bool = False,
) -> tuple[list[PlanTrade], pd.Series]:
    """Trades (closed and open) and the daily equity curve, starting at 1.0."""
    ordered = sorted(plans, key=lambda p: p.as_of)
    fills = {d: p for p in ordered if (d := _next_day(days, p.as_of)) is not None}
    if not fills:
        return [], pd.Series(dtype=float)
    sim = _Sim(opens, closes, buy_rate, sell_rate, swing)
    start = min(fills)
    for day in (d for d in days if d >= start):
        sim.sell_stops(day)
        sim.sell_targets(day)
        sim.sell_expired(day)
        if day in fills:
            sim.rebalance(day, fills[day])
        sim.mark(day)
    return sim.finish(days[-1]), pd.Series(sim.equity, dtype=float)


class _Sim:
    def __init__(
        self,
        opens: pd.DataFrame,
        closes: pd.DataFrame,
        buy_rate: float,
        sell_rate: float,
        swing: bool = False,
    ):
        self.opens, self.closes = opens, closes
        self.swing = swing
        self.stopped_on: dict[str, date] = {}
        self.buy_rate, self.sell_rate = buy_rate, sell_rate
        self.cash = 1.0
        self.held: dict[str, _Position] = {}
        self.last: dict[str, float] = {}
        self.stops: list[str] = []
        self.targets: list[str] = []
        self.trades: list[PlanTrade] = []
        self.equity: dict[date, float] = {}

    def sell_stops(self, day: date) -> None:
        for symbol in self.stops:
            if symbol in self.held:
                self._sell(symbol, day, ExitReason.STOP)
                self.stopped_on[symbol] = day
        self.stops = []

    def sell_targets(self, day: date) -> None:
        for symbol in self.targets:
            if symbol in self.held:
                self._sell(symbol, day, ExitReason.TARGET)
        self.targets = []

    def sell_expired(self, day: date) -> None:
        for symbol, pos in list(self.held.items()):
            if hold_over(pos.entry_day, day, pos.hold_weeks):
                self._sell(symbol, day, ExitReason.HOLD)

    def rebalance(self, day: date, plan: AiPlan) -> None:
        value = self.cash + sum(
            p.units * self._price(self.opens, s, day) for s, p in self.held.items()
        )
        for line in plan.buys:
            price = self._cell(self.opens, line.symbol, day)
            if line.symbol in self.held or math.isnan(price) or price <= 0:
                continue
            if self.swing and not self._may_buy(line.symbol, day):
                continue
            amount = min(line.weight * value, self.cash)
            if amount <= 0:
                continue
            self.cash -= amount
            stop = 1 - (line.stop_pct or 0.0)
            up = 1 + float(PROFIT_TARGET_R) * (
                line.stop_pct or 0.0
            )  # fill + 2R, R = the stop distance
            hold = line.hold_weeks or MIN_HOLD_WEEKS
            units = amount * (1 - self.buy_rate) / price
            self.held[line.symbol] = _Position(
                line.weight, plan.as_of, hold, day, price, units, price * stop, price * up
            )
            self.last[line.symbol] = price

    def _may_buy(self, symbol: str, day: date) -> bool:
        if len(self.held) >= SWING_MAX_OPEN:
            return False
        stopped = self.stopped_on.get(symbol)
        return stopped is None or (day - stopped).days >= SWING_COOLDOWN_DAYS

    def mark(self, day: date) -> None:
        for symbol, pos in self.held.items():
            close = self._cell(self.closes, symbol, day)
            if not math.isnan(close):
                self.last[symbol] = close
                if close < pos.stop_level:
                    self.stops.append(symbol)
                elif close >= pos.target_level:
                    self.targets.append(symbol)
        self.equity[day] = self.cash + sum(p.units * self.last[s] for s, p in self.held.items())

    def finish(self, last_day: date) -> list[PlanTrade]:
        for symbol, pos in self.held.items():
            self.trades.append(
                self._trade(symbol, pos, last_day, self.last[symbol], ExitReason.OPEN)
            )
        return self.trades

    def _sell(self, symbol: str, day: date, reason: ExitReason) -> None:
        pos = self.held.pop(symbol)
        price = self._price(self.opens, symbol, day)
        self.cash += pos.units * price * (1 - self.sell_rate)
        self.trades.append(self._trade(symbol, pos, day, price, reason))

    def _trade(
        self, symbol: str, pos: _Position, day: date, price: float, reason: ExitReason
    ) -> PlanTrade:
        return PlanTrade(
            symbol,
            pos.plan_as_of,
            pos.line_weight,
            pos.entry_day,
            pos.entry_price,
            day,
            price,
            reason,
            pos.stop_level,
            pos.target_level,
            pos.hold_weeks,
        )

    def _price(self, frame: pd.DataFrame, symbol: str, day: date) -> float:
        """Price that day, or the last known close (a stock that stopped trading)."""
        price = self._cell(frame, symbol, day)
        return self.last.get(symbol, math.nan) if math.isnan(price) else price

    @staticmethod
    def _cell(frame: pd.DataFrame, symbol: str, day: date) -> float:
        if symbol not in frame.columns or day not in frame.index:
            return math.nan
        try:
            return float(frame.at[day, symbol])  # type: ignore[arg-type]  # loosely typed cell
        except (TypeError, ValueError):
            return math.nan


def _next_day(days: Sequence[date], day: date) -> date | None:
    later = [d for d in days if d > day]
    return later[0] if later else None


def hold_over(entry: date, day: date, weeks: int) -> bool:
    """True once `weeks` weeks have passed since the fill day."""
    return day >= hold_until(entry, weeks)


def hold_until(entry: date, weeks: int) -> date:
    """First day the hold is over: `weeks` weeks after the fill day."""
    return entry + timedelta(weeks=weeks)
