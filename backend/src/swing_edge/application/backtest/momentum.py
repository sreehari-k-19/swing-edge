"""Monthly momentum portfolio backtest (ADR 0005).

On each month's last trading day T: rank the universe by 6-1 momentum and pick targets
(rank buffer; no new buys in a weak market). At T+1's open: sell what left, then buy new
names at equal weight (equity / top_n each). Costs apply per side. Equity is marked at
every close. A stock with no bar is marked and sold at its last known close.
Not modelled in v1 (stated in reports): interest on idle cash, re-weighting existing
holdings, the drawdown brake (its would-be dates are recorded instead).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import pandas as pd

from swing_edge.application.backtest.engine import BacktestData
from swing_edge.domain.portfolio.momentum import (
    DEFAULT_MOMENTUM,
    MomentumParams,
    is_weak_market,
    momentum_scores,
    month_ends,
    select_portfolio,
)
from swing_edge.domain.risk.costs import CostModel, side_costs
from swing_edge.domain.risk.money import floor_quantity, to_decimal

BRAKE_LEVEL = 0.15  # proposal: cash at 15% portfolio drawdown (recorded, not enforced in v1)


@dataclass(frozen=True, slots=True)
class MomentumConfig:
    capital: Decimal = Decimal(1_000_000)
    params: MomentumParams = DEFAULT_MOMENTUM
    costs: CostModel = field(default_factory=CostModel)


@dataclass(frozen=True, slots=True)
class Holding:
    symbol: str
    quantity: int
    entry_date: date
    entry_price: Decimal


@dataclass(frozen=True, slots=True)
class Exit:
    symbol: str
    entry_date: date
    exit_date: date
    entry_price: Decimal
    exit_price: Decimal
    quantity: int


@dataclass(frozen=True, slots=True)
class MomentumResult:
    equity: pd.Series
    exits: tuple[Exit, ...]
    costs_paid: Decimal
    traded_value: Decimal
    brake_events: tuple[date, ...]

    def turnover_per_year(self) -> float:
        """Traded value (buys + sells) per year as a multiple of average equity."""
        if self.equity.empty:
            return 0.0
        span = pd.Timestamp(self.equity.index[-1]) - pd.Timestamp(self.equity.index[0])
        years: float = max(float(span.days) / 365.25, 1e-9)
        average = float(self.equity.mean())
        return float(self.traded_value) / average / years


def run_momentum(data: BacktestData, config: MomentumConfig) -> MomentumResult:
    """Simulate the monthly momentum portfolio over `data.days`."""
    return _MomentumSim(data, config).run()


class _MomentumSim:
    def __init__(self, data: BacktestData, config: MomentumConfig) -> None:
        self.data, self.config = data, config
        closes = pd.DataFrame({s: f["close"] for s, f in data.bars.items()})
        self.scores = momentum_scores(closes, config.params)
        self.closes = _price_map(data.bars, "close")
        self.opens = _price_map(data.bars, "open")
        self.cash = config.capital
        self.costs = self.traded = Decimal(0)
        self.held: dict[str, Holding] = {}
        self.last_close: dict[str, Decimal] = {}
        self.exits: list[Exit] = []

    def run(self) -> MomentumResult:
        rebalance = set(month_ends(self.data.days))
        equity: dict[date, float] = {}
        pending: list[str] | None = None
        peak, braked, brakes = 0.0, False, []
        for day in self.data.days:
            if pending is not None:
                self._sell(day, pending)
                self._buy(day, pending)
                pending = None
            for s in self.held:
                price = self.closes.get(s, {}).get(day)
                if price is not None:
                    self.last_close[s] = price
            value = float(self._value())
            equity[day] = value
            peak = max(peak, value)
            hit = value <= (1 - BRAKE_LEVEL) * peak
            if hit and not braked:
                brakes.append(day)
            braked = hit
            if day in rebalance and day in self.scores.index:
                pending = self._targets(day)
        return MomentumResult(
            pd.Series(equity, dtype=float),
            tuple(self.exits),
            self.costs,
            self.traded,
            tuple(brakes),
        )

    def _targets(self, day: date) -> list[str]:
        regime = self.data.regime.get(day)
        row = self.scores.loc[day]
        scores = row if isinstance(row, pd.Series) else row.iloc[0]
        return select_portfolio(
            scores,
            self.data.universe.get(day, frozenset()),
            set(self.held),
            self.config.params,
            allow_new=not is_weak_market(regime.value if regime else None),
        )

    def _value(self) -> Decimal:
        held = (self.last_close.get(s, h.entry_price) * h.quantity for s, h in self.held.items())
        return self.cash + sum(held, Decimal(0))

    def _sell(self, day: date, targets: Sequence[str]) -> None:
        for symbol in [s for s in self.held if s not in targets]:
            h = self.held.pop(symbol)
            price = self.opens.get(symbol, {}).get(day) or self.last_close.get(
                symbol, h.entry_price
            )
            fee = side_costs(price, h.quantity, self.config.costs, buy=False)
            self.cash += price * h.quantity - fee
            self.costs += fee
            self.traded += price * h.quantity
            self.exits.append(Exit(symbol, h.entry_date, day, h.entry_price, price, h.quantity))

    def _buy(self, day: date, targets: Sequence[str]) -> None:
        slot = self._value() / self.config.params.top_n
        for symbol in [s for s in targets if s not in self.held]:
            price = self.opens.get(symbol, {}).get(day)
            budget = min(slot, self.cash)
            if price is None or price <= 0 or budget <= 0:
                continue
            qty = floor_quantity(budget / (price * (1 + _buy_cost_rate(self.config.costs))))
            # Never spend more than the cash on hand, costs included.
            while (
                qty > 0
                and price * qty + side_costs(price, qty, self.config.costs, buy=True) > self.cash
            ):
                qty -= 1
            if qty < 1:
                continue
            fee = side_costs(price, qty, self.config.costs, buy=True)
            self.cash -= price * qty + fee
            self.costs += fee
            self.traded += price * qty
            self.held[symbol] = Holding(symbol, qty, day, price)
            self.last_close[symbol] = price


def _buy_cost_rate(m: CostModel) -> Decimal:
    """Variable buy-side cost as a share of value (fixed fees are checked separately)."""
    return (
        m.stt_rate
        + m.stamp_duty_rate
        + m.slippage_rate
        + (m.exchange_rate + m.sebi_rate) * (1 + m.gst_rate)
    )


def _price_map(bars: Mapping[str, pd.DataFrame], column: str) -> dict[str, dict[date, Decimal]]:
    out: dict[str, dict[date, Decimal]] = {}
    for symbol, frame in bars.items():
        values = frame[column].tolist()
        out[symbol] = {
            d: to_decimal(float(v)) for d, v in zip(frame.index, values, strict=True) if pd.notna(v)
        }
    return out
