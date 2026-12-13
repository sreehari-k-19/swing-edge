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
from swing_edge.domain.portfolio.rebalance import buy_quantity
from swing_edge.domain.risk.costs import CostModel, side_costs
from swing_edge.domain.risk.money import to_decimal

BRAKE_LEVEL = 0.15  # proposal: cash at 15% portfolio drawdown (recorded, not enforced in v1)


@dataclass(frozen=True, slots=True)
class MomentumConfig:
    capital: Decimal = Decimal(1_000_000)
    params: MomentumParams = DEFAULT_MOMENTUM
    costs: CostModel = field(default_factory=CostModel)
    # Drawdown brake (user decision 2026-12-12): half exposure at 10%, cash at 15%,
    # back to full at the first month-end with a bullish regime (peak resets then).
    enforce_brake: bool = False
    half_at: float = 0.10
    cash_at: float = BRAKE_LEVEL
    # Phase 2 re-ranker: per month-end, symbols best first. They rank above every other
    # stock, in this order; the top-n and buffer rules then apply as usual.
    rerank: Mapping[date, Sequence[str]] | None = None
    # AI strategy lab (ADR 0007): rank by this date x symbol panel instead of momentum.
    # Top-n, buffer, regime rule, costs and fills stay exactly the same.
    scores: pd.DataFrame | None = None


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
        if config.scores is not None:
            self.scores = config.scores.reindex(index=closes.index, columns=closes.columns)
        else:
            self.scores = momentum_scores(closes, config.params)
        if config.rerank:
            _apply_rerank(self.scores, config.rerank)
        self.closes = _price_map(data.bars, "close")
        self.opens = _price_map(data.bars, "open")
        self.cash = config.capital
        self.costs = self.traded = Decimal(0)
        self.held: dict[str, Holding] = {}
        self.last_close: dict[str, Decimal] = {}
        self.exits: list[Exit] = []
        self.exposure = 1.0  # 1.0 normal, 0.5 half, 0.0 cash (brake)

    def run(self) -> MomentumResult:
        rebalance = set(month_ends(self.data.days))
        equity: dict[date, float] = {}
        pending: list[str] | None = None
        peak, braked, brakes = 0.0, False, []
        cut: float | None = None  # brake exposure to apply at the next open
        for day in self.data.days:
            if cut is not None:
                self._scale_down(day, cut)
                cut = None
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
            if self.config.enforce_brake:
                cut, peak = self._brake(day, value, peak, day in rebalance)
            if day in rebalance and day in self.scores.index and self.exposure > 0:
                pending = self._targets(day)
        return MomentumResult(
            pd.Series(equity, dtype=float),
            tuple(self.exits),
            self.costs,
            self.traded,
            tuple(brakes),
        )

    def _brake(
        self, day: date, value: float, peak: float, month_end: bool
    ) -> tuple[float | None, float]:
        """Exposure cut to apply tomorrow (or None) and the possibly reset peak."""
        drawdown = 1 - value / peak if peak else 0.0
        regime = self.data.regime.get(day)
        if self.exposure < 1 and month_end and regime is not None and regime.value == "bullish":
            self.exposure = 1.0
            return None, value  # back in; drawdown measured from here
        if self.exposure > 0 and drawdown >= self.config.cash_at:
            self.exposure = 0.0
            return 0.0, peak
        if self.exposure == 1 and drawdown >= self.config.half_at:
            self.exposure = 0.5
            return 0.5, peak
        return None, peak

    def _scale_down(self, day: date, keep: float) -> None:
        """Sell (1 - keep) of every holding at today's open."""
        for symbol in list(self.held):
            h = self.held[symbol]
            sell = h.quantity - int(h.quantity * keep)
            if sell <= 0:
                continue
            price = self.opens.get(symbol, {}).get(day) or self.last_close.get(
                symbol, h.entry_price
            )
            fee = side_costs(price, sell, self.config.costs, buy=False)
            self.cash += price * sell - fee
            self.costs += fee
            self.traded += price * sell
            self.exits.append(Exit(symbol, h.entry_date, day, h.entry_price, price, sell))
            if sell == h.quantity:
                del self.held[symbol]
            else:
                self.held[symbol] = Holding(symbol, h.quantity - sell, h.entry_date, h.entry_price)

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
        slot = self._value() * Decimal(str(self.exposure)) / self.config.params.top_n
        for symbol in [s for s in targets if s not in self.held]:
            price = self.opens.get(symbol, {}).get(day)
            if price is None:
                continue
            qty = buy_quantity(slot, self.cash, price, self.config.costs)
            if qty < 1:
                continue
            fee = side_costs(price, qty, self.config.costs, buy=True)
            self.cash -= price * qty + fee
            self.costs += fee
            self.traded += price * qty
            self.held[symbol] = Holding(symbol, qty, day, price)
            self.last_close[symbol] = price


def _price_map(bars: Mapping[str, pd.DataFrame], column: str) -> dict[str, dict[date, Decimal]]:
    out: dict[str, dict[date, Decimal]] = {}
    for symbol, frame in bars.items():
        values = frame[column].tolist()
        out[symbol] = {
            d: to_decimal(float(v)) for d, v in zip(frame.index, values, strict=True) if pd.notna(v)
        }
    return out


RERANK_TOP = 1e9  # above any real momentum score


def _apply_rerank(scores: pd.DataFrame, order: Mapping[date, Sequence[str]]) -> None:
    for day, symbols in order.items():
        if day not in scores.index:
            continue
        for i, s in enumerate(symbols):
            # only stocks momentum can rank (enough history), as in the training data
            if s in scores.columns and pd.notna(scores.at[day, s]):
                scores.at[day, s] = RERANK_TOP - i
