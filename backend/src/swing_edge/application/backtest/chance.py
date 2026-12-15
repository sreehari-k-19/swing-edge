"""v3 "enter any day" backtester (ADR 0011, step S2). Same domain rules as the live run.

Day order (signal on T, act on T+1), as ADR 0004:
1. Fill pending orders at T's open; stop and target come from the fill price.
2. Exits on T's bar (`exit_on_bar`: time stop at the open, gap past the stop at the open,
   stop before target on the same bar).
3. Mark equity at the close.
4. Triggers at T's close -> spec risk limits (`plan_chance`) -> orders for T+1.
"""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal

import pandas as pd

from swing_edge.domain.chance.buy_time import EntryFill
from swing_edge.domain.chance.exits import (
    STALE_DAYS,
    ChanceExit,
    ExitLevels,
    ExitRule,
    exit_levels,
    exit_on_bar,
)
from swing_edge.domain.chance.plan import plan_chance
from swing_edge.domain.market.models import Regime
from swing_edge.domain.risk.costs import CostModel, side_costs
from swing_edge.domain.risk.money import floor_quantity, to_decimal
from swing_edge.domain.risk.portfolio import OpenPosition, PortfolioState
from swing_edge.domain.risk.settings import RiskSettings

CASH_BUFFER = Decimal("0.01")  # keep cash for charges when buying with the last of it


@dataclass(frozen=True, slots=True)
class ChanceData:
    """Inputs keyed by trading day. Bars are split-adjusted OHLC per symbol."""

    days: Sequence[date]
    bars: Mapping[str, pd.DataFrame]
    triggers: Mapping[date, Sequence[str]]  # best first; leaders + trigger + universe already
    regime: Mapping[date, Regime | None]
    no_buy: Mapping[date, frozenset[str]] = field(default_factory=dict)  # bans, ASM/GSM
    sectors: Mapping[str, str] = field(default_factory=dict)
    # Buy-time study: where (symbol, day) fills. None result = no buy. Default: the open.
    entry: Callable[[str, date], EntryFill | None] | None = None
    # Paper lane switch: on these days new buys are blocked; exits always run (user, 2026-12-15).
    off_days: frozenset[date] = frozenset()


@dataclass(frozen=True, slots=True)
class ChanceConfig:
    rule: ExitRule
    capital: Decimal = Decimal(1_000_000)
    risk: RiskSettings = field(default_factory=RiskSettings)
    costs: CostModel = field(default_factory=CostModel)
    # As the old backtester (user decision 2026-12-12): the 15% drawdown pause means "stop
    # and review"; a backtest cannot review, so it keeps trading. The 10% brake stays.
    pause_on_drawdown: bool = False

    def trading_risk(self) -> RiskSettings:
        if self.pause_on_drawdown:
            return self.risk
        return replace(self.risk, drawdown_pause_pct=Decimal("0.99"))


@dataclass(frozen=True, slots=True)
class ChanceTrade:
    symbol: str
    signal_date: date
    entry_date: date
    entry_price: Decimal
    quantity: int
    stop: Decimal
    target: Decimal
    exit_date: date
    exit_price: Decimal
    exit_kind: ChanceExit
    costs: Decimal  # both sides, slippage included
    pnl: Decimal  # net of costs

    @property
    def r_multiple(self) -> Decimal:
        return self.pnl / ((self.entry_price - self.stop) * self.quantity)


@dataclass(frozen=True, slots=True)
class ChanceHolding:
    """A position still open on the last day."""

    symbol: str
    entry_date: date
    entry_price: Decimal
    quantity: int
    stop: Decimal
    target: Decimal
    days_held: int
    last_close: Decimal


@dataclass(frozen=True, slots=True)
class ChanceOrder:
    """A buy planned at the last close, to fill at the next open."""

    symbol: str
    quantity: int
    signal_date: date
    ref_price: Decimal  # the signal close the size was worked from


@dataclass(frozen=True, slots=True)
class ChanceResult:
    trades: tuple[ChanceTrade, ...]
    equity: pd.Series
    rejections: Mapping[str, int]
    open_symbols: tuple[str, ...] = ()
    holdings: tuple[ChanceHolding, ...] = ()
    pending: tuple[ChanceOrder, ...] = ()  # orders for the next open (the live card)
    cash: Decimal = Decimal(0)


@dataclass(slots=True)
class _Pos:
    symbol: str
    signal_date: date
    entry_date: date
    entry_price: Decimal
    quantity: int
    levels: ExitLevels
    buy_cost: Decimal
    last_close: Decimal
    first_range: tuple[Decimal, Decimal] | None = None  # high, low after an intraday fill
    days_held: int = 0
    stale_days: int = 0


@dataclass(frozen=True, slots=True)
class _Order:
    symbol: str
    quantity: int
    signal_date: date
    planned_risk: Decimal
    ref_price: Decimal


def run_chance(data: ChanceData, config: ChanceConfig) -> ChanceResult:
    """Simulate every day in `data.days`; open positions at the end stay open (marked)."""
    return _Sim(data, config).run()


class _Sim:
    def __init__(self, data: ChanceData, config: ChanceConfig) -> None:
        self.data, self.config = data, config
        self.risk = config.trading_risk()
        self.cash = config.capital
        self.equity_now = config.capital
        self.open: dict[str, _Pos] = {}
        self.closed: list[ChanceTrade] = []
        self.rejections: Counter[str] = Counter()
        self.equity: dict[date, float] = {}
        self.rows = {s: {d: i for i, d in enumerate(f.index)} for s, f in data.bars.items()}

    def run(self) -> ChanceResult:
        peak = week_start = self.config.capital
        pending: list[_Order] = []
        prev: date | None = None
        for day in self.data.days:
            if prev is not None and day.isocalendar()[1] != prev.isocalendar()[1]:
                week_start = to_decimal(self.equity[prev])
            self._fill(day, pending)
            self._exits(day)
            value = self.cash + sum(
                (p.last_close * p.quantity for p in self.open.values()), Decimal(0)
            )
            peak = max(peak, value)
            self.equity_now = value
            self.equity[day] = float(value)
            pending = self._orders(day, PortfolioState(value, peak, value - week_start))
            prev = day
        return ChanceResult(
            tuple(self.closed),
            pd.Series(self.equity, dtype=float),
            dict(self.rejections),
            tuple(sorted(self.open)),
            tuple(_holding(p) for p in self.open.values()),
            tuple(ChanceOrder(o.symbol, o.quantity, o.signal_date, o.ref_price) for o in pending),
            self.cash,
        )

    def _bar(self, symbol: str, day: date) -> dict[str, Decimal] | None:
        pos = self.rows.get(symbol, {}).get(day)
        if pos is None:
            return None
        row = self.data.bars[symbol].iloc[pos]
        return {k: to_decimal(float(row[k])) for k in ("open", "high", "low", "close")}

    def _fill(self, day: date, pending: Sequence[_Order]) -> None:
        for order in pending:
            bar = self._bar(order.symbol, day)
            if bar is None:
                self.rejections["no_bar_on_entry"] += 1
                continue
            fill = self.data.entry(order.symbol, day) if self.data.entry else None
            if self.data.entry and fill is None:
                self.rejections["buy_rule_not_met"] += 1
                continue
            price = fill.price if fill else bar["open"]
            qty = self._fill_quantity(order, price)
            if qty < 1:
                self.rejections["no_cash"] += 1
                continue
            cost = side_costs(price, qty, self.config.costs, buy=True)
            self.cash -= price * qty + cost
            levels = exit_levels(price, self.config.rule)
            self.open[order.symbol] = _Pos(
                order.symbol,
                order.signal_date,
                day,
                price,
                qty,
                levels,
                cost,
                price,
                (fill.high, fill.low) if fill else None,
            )

    def _fill_quantity(self, order: _Order, price: Decimal) -> int:
        """Fewer shares after a gap up: risk and the per-stock cap stay as planned (spec)."""
        by_risk = floor_quantity(order.planned_risk / (price * self.config.rule.stop_pct))
        by_cash = floor_quantity(self.cash / (price * (1 + CASH_BUFFER)))
        cap = self.risk.max_position_pct * self.equity_now / price
        return min(order.quantity, by_risk, by_cash, floor_quantity(cap))

    def _exits(self, day: date) -> None:
        for symbol in list(self.open):
            p, bar = self.open[symbol], self._bar(symbol, day)
            if bar is None:  # suspended: hold at the last close, give up after a while
                p.stale_days += 1
                if p.stale_days >= STALE_DAYS:
                    self._sell(p, day, ChanceExit.NO_DATA, p.last_close)
                continue
            p.stale_days = 0
            open_, high, low = bar["open"], bar["high"], bar["low"]
            if day == p.entry_date:
                open_ = p.entry_price
                high, low = p.first_range or (high, low)
            hit = exit_on_bar(
                open_,
                high,
                low,
                p.levels,
                days_held=p.days_held,
                rule=self.config.rule,
            )
            if hit is None:
                p.days_held += 1
                p.last_close = bar["close"]
                continue
            self._sell(p, day, *hit)

    def _sell(self, p: _Pos, day: date, kind: ChanceExit, price: Decimal) -> None:
        sell_cost = side_costs(price, p.quantity, self.config.costs, buy=False)
        self.cash += price * p.quantity - sell_cost
        self.closed.append(_closed(p, day, kind, price, sell_cost))
        del self.open[p.symbol]

    def _orders(self, day: date, state: PortfolioState) -> list[_Order]:
        regime = self.data.regime.get(day)
        triggers = self.data.triggers.get(day, ())
        if day in self.data.off_days:  # switched off: no new buys (exits still run)
            self.rejections["switched_off"] += len(triggers)
            return []
        if regime is None:  # v2 rule: unknown market = no new buys
            self.rejections["no_regime"] += len(triggers)
            return []
        state = PortfolioState(state.capital, state.peak_equity, state.week_pnl, self._held())
        orders: list[_Order] = []
        blocked = self.data.no_buy.get(day, frozenset())
        for symbol in triggers:
            bar = self._bar(symbol, day)
            if symbol in blocked or bar is None:
                self.rejections["no_buy" if symbol in blocked else "no_bar"] += 1
                continue
            sector = self.data.sectors.get(symbol)
            plan = plan_chance(
                symbol,
                sector,
                bar["close"],
                state=state,
                regime=regime,
                settings=self.risk,
                rule=self.config.rule,
                costs=self.config.costs,
            )
            if plan.quantity < 1:
                self.rejections.update(r.value for r in plan.rejected)
                continue
            orders.append(_Order(symbol, plan.quantity, day, plan.planned_risk, bar["close"]))
            planned = OpenPosition(symbol, sector, plan.planned_risk)
            state = PortfolioState(
                state.capital, state.peak_equity, state.week_pnl, (*state.positions, planned)
            )
        return orders

    def _held(self) -> tuple[OpenPosition, ...]:
        return tuple(
            OpenPosition(
                p.symbol,
                self.data.sectors.get(p.symbol),
                max(Decimal(0), (p.entry_price - p.levels.stop) * p.quantity),
            )
            for p in self.open.values()
        )


def _holding(p: _Pos) -> ChanceHolding:
    return ChanceHolding(
        p.symbol,
        p.entry_date,
        p.entry_price,
        p.quantity,
        p.levels.stop,
        p.levels.target,
        p.days_held,
        p.last_close,
    )


def _closed(
    p: _Pos, day: date, kind: ChanceExit, price: Decimal, sell_cost: Decimal
) -> ChanceTrade:
    costs = p.buy_cost + sell_cost
    return ChanceTrade(
        symbol=p.symbol,
        signal_date=p.signal_date,
        entry_date=p.entry_date,
        entry_price=p.entry_price,
        quantity=p.quantity,
        stop=p.levels.stop,
        target=p.levels.target,
        exit_date=day,
        exit_price=price,
        exit_kind=kind,
        costs=costs,
        pnl=(price - p.entry_price) * p.quantity - costs,
    )
