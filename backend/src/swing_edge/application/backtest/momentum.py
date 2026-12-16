"""Monthly momentum portfolio backtest (ADR 0005).

On each month's last trading day T: rank the universe by 6-1 momentum and pick targets
(rank buffer; no new buys in a weak market). At T+1's open: sell what left, then buy new
names at equal weight (equity / top_n each). Costs apply per side. Equity is marked at
every close. A stock with no bar is marked and sold at its last known close.
Not modelled in v1 (stated in reports): interest on idle cash, re-weighting existing
holdings, the drawdown brake (its would-be dates are recorded instead).
"""

import math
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

VOL_DAYS = 60  # inverse-volatility sizing window (ADR 0009 B)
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
    # ADR 0009 option B (lab rules, fixed formulas; defaults = v2 exactly):
    stop_pct: float | None = None  # trailing stop: close this far below the high since buying
    # ADR 0016 research: sell at the next open after a close this far above the buy price.
    target_pct: float | None = None
    rebalance_every: int = 1  # rebalance every N month-ends (hold 1-3 months)
    # ADR 0016 research: rebalance every N trading days instead of at month-ends (2-3 weeks).
    rebalance_days: int | None = None
    size_mode: str = "equal"  # "equal" | "inverse_vol" (new buys weighted by 1 / 60-day vol)
    extra_weak: frozenset[date] = frozenset()  # L9 market guard: more no-new-buys days
    # v2.1 study: sector cap, and dividends as a yield of the previous close, per ex-date.
    sectors: Mapping[str, str] | None = None
    max_per_sector: int | None = None
    dividends: Mapping[date, Mapping[str, float]] | None = None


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
        self.high: dict[str, Decimal] = {}  # highest close since buying (trailing stop)
        self.vol = (
            closes.pct_change(fill_method=None).rolling(VOL_DAYS).std()
            if config.size_mode == "inverse_vol"
            else None
        )
        self.decided: date | None = None  # the close the pending targets were chosen at

    def run(self) -> MomentumResult:
        rebalance = self._rebalance_days()
        equity: dict[date, float] = {}
        pending: list[str] | None = None
        stopped: list[str] = []  # stop breached at yesterday's close: sell at today's open
        peak, braked, brakes = 0.0, False, []
        cut: float | None = None  # brake exposure to apply at the next open
        for day in self.data.days:
            self._dividends(day)
            if cut is not None:
                self._scale_down(day, cut)
                cut = None
            if stopped:
                self._sell(day, [s for s in self.held if s not in stopped])
                stopped = []
            if pending is not None:
                self._sell(day, pending)
                self._buy(day, pending)
                pending = None
            for s in self.held:
                price = self.closes.get(s, {}).get(day)
                if price is not None:
                    self.last_close[s] = price
            stopped = self._stop_breaches()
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
                self.decided = day
        return MomentumResult(
            pd.Series(equity, dtype=float),
            tuple(self.exits),
            self.costs,
            self.traded,
            tuple(brakes),
        )

    def _rebalance_days(self) -> set[date]:
        """Month-ends (every N-th), or every N trading days in the research variant."""
        n = self.config.rebalance_days
        if n is not None:
            return set(self.data.days[n - 1 :: n])
        return set(month_ends(self.data.days)[:: self.config.rebalance_every])

    def _dividends(self, day: date) -> None:
        """Cash on the ex-date to whoever held at the previous close (tax not modelled)."""
        for symbol, rate in (self.config.dividends or {}).get(day, {}).items():
            h = self.held.get(symbol)
            if h is not None:
                price = self.last_close.get(symbol, h.entry_price)
                self.cash += to_decimal(float(price) * rate * h.quantity)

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
            allow_new=not is_weak_market(regime.value if regime else None)
            and day not in self.config.extra_weak,
            sectors=self.config.sectors,
            max_per_sector=self.config.max_per_sector,
        )

    def _value(self) -> Decimal:
        held = (self.last_close.get(s, h.entry_price) * h.quantity for s, h in self.held.items())
        return self.cash + sum(held, Decimal(0))

    def _stop_breaches(self) -> list[str]:
        """Holdings to sell at the next open: the close fell more than `stop_pct` below the high
        since buying, or rose to `target_pct` above the buy price (ADR 0016 research)."""
        cfg = self.config
        if cfg.stop_pct is None and cfg.target_pct is None:
            return []
        out = []
        for s, holding in self.held.items():
            close = self.last_close.get(s)
            if close is None:
                continue
            high = max(self.high.get(s, close), close)
            self.high[s] = high
            stop_hit = cfg.stop_pct is not None and close < high * Decimal(str(1 - cfg.stop_pct))
            target = holding.entry_price * Decimal(str(1 + (cfg.target_pct or 0)))
            if stop_hit or (cfg.target_pct is not None and close >= target):
                out.append(s)
        return out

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
            self.high.pop(symbol, None)

    def _buy(self, day: date, targets: Sequence[str]) -> None:
        slot = self._value() * Decimal(str(self.exposure)) / self.config.params.top_n
        weights = self._weights(targets)
        for symbol in [s for s in targets if s not in self.held]:
            price = self.opens.get(symbol, {}).get(day)
            if price is None:
                continue
            qty = buy_quantity(
                slot * weights.get(symbol, Decimal(1)), self.cash, price, self.config.costs
            )
            if qty < 1:
                continue
            fee = side_costs(price, qty, self.config.costs, buy=True)
            self.cash -= price * qty + fee
            self.costs += fee
            self.traded += price * qty
            self.held[symbol] = Holding(symbol, qty, day, price)
            self.last_close[symbol] = price
            self.high[symbol] = price

    def _weights(self, targets: Sequence[str]) -> dict[str, Decimal]:
        """Slot multipliers: 1 for equal weight; for inverse_vol, average 1 over the targets."""
        if self.vol is None or self.decided is None or self.decided not in self.vol.index:
            return {}
        row = self.vol.loc[self.decided]
        vols = {s: v for s in targets if s in row.index and (v := _cell(row[s])) > 0}
        if not vols:
            return {}
        typical = sorted(vols.values())[len(vols) // 2]
        inverse = {s: 1 / vols.get(s, typical) for s in targets}
        mean = sum(inverse.values()) / len(inverse)
        return {s: Decimal(str(v / mean)) for s, v in inverse.items()}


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


def _cell(value: object) -> float:
    """A pandas cell as float; 0 when missing (treated as unknown volatility)."""
    try:
        number = float(value)  # type: ignore[arg-type]  # pandas cells are loosely typed
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if math.isnan(number) else number
