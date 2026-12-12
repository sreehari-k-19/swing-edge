"""Event-driven backtester (ADR 0004). Same domain rules as the live run.

Inputs are prepared up front (`BacktestData`); the loop does portfolio work only.
Signal on day T's close, orders act on T+1. See ADR 0004 for the day order.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal

import pandas as pd

from swing_edge.domain.journal.models import ExitReason, Trade
from swing_edge.domain.journal.stats import PerformanceStats, r_stats
from swing_edge.domain.market.events import CorporateEvent
from swing_edge.domain.market.models import Regime
from swing_edge.domain.risk.costs import CostModel, round_trip_costs
from swing_edge.domain.risk.engine import PlanInput, plan_trade
from swing_edge.domain.risk.exits import ExitKind, exit_fill
from swing_edge.domain.risk.models import TradeCard
from swing_edge.domain.risk.money import to_decimal, to_rupees
from swing_edge.domain.risk.portfolio import OpenPosition, PortfolioState
from swing_edge.domain.risk.settings import RiskSettings
from swing_edge.domain.signals.event_filter import event_reasons
from swing_edge.domain.signals.models import SetupType, Signal
from swing_edge.domain.signals.quality import quality_reasons
from swing_edge.domain.signals.scoring import ScoreInputs, ScoreSettings, rank_signals, score_signal
from swing_edge.domain.signals.setups import HOLD_DAYS, setup_allowed
from swing_edge.domain.signals.trend_pullback import features_at

# ASSUMPTION (confirmed by the user 2026-12-12): without the trailing exit (later variant),
# close any trade still open after 15 trading days at that day's close.
MAX_HOLD_DAYS = 15


@dataclass(frozen=True, slots=True)
class BacktestData:
    """Everything the loop needs, keyed by trading day. Prices are split-adjusted."""

    days: Sequence[date]
    bars: Mapping[str, pd.DataFrame]  # per symbol: OHLCV + indicators, indexed by date
    triggers: Mapping[date, Sequence[str]]  # symbols whose setup triggered at that close
    universe: Mapping[date, frozenset[str]]
    regime: Mapping[date, Regime | None]
    bans: Mapping[date, frozenset[str]] = field(default_factory=dict)
    events: Sequence[CorporateEvent] = ()
    nifty_ret_63: Mapping[date, float] = field(default_factory=dict)
    setup: SetupType = SetupType.TREND_PULLBACK  # spec: test each setup on its own


@dataclass(frozen=True, slots=True)
class ClosedTrade:
    trade: Trade
    signal_date: date
    regime: Regime
    score: float


@dataclass(frozen=True, slots=True)
class BacktestResult:
    trades: tuple[ClosedTrade, ...]
    equity: pd.Series
    rejections: Mapping[str, int]
    pause_events: tuple[date, ...] = ()  # days the 15% drawdown pause would have fired

    def stats(self) -> PerformanceStats:
        rs = [float(t.trade.r_multiple or 0) for t in self.trades]
        return r_stats(rs, self.equity)

    def stats_by(self, key: Callable[[ClosedTrade], str]) -> dict[str, PerformanceStats]:
        """Stats per group (e.g. by year or regime); drawdown is not split by group."""
        groups: dict[str, list[float]] = defaultdict(list)
        for t in self.trades:
            groups[key(t)].append(float(t.trade.r_multiple or 0))
        return {k: r_stats(v) for k, v in sorted(groups.items())}


@dataclass(slots=True)
class _Open:
    card: TradeCard
    signal_date: date
    regime: Regime
    entry_date: date
    entry_price: Decimal
    days_held: int = 0
    best_close: Decimal = Decimal(0)
    last_close: Decimal = Decimal(0)


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    capital: Decimal = Decimal(1_000_000)
    risk: RiskSettings = field(default_factory=RiskSettings)
    costs: CostModel = field(default_factory=CostModel)
    scoring: ScoreSettings = field(default_factory=ScoreSettings)
    # The spec's 15% drawdown pause means "stop and review"; in a backtest nobody reviews,
    # so the pause would never lift (user decision 2026-12-12). By default the backtest keeps
    # trading and records each date the pause would have fired. The 10% half-size brake stays.
    pause_on_drawdown: bool = False

    def trading_risk(self) -> RiskSettings:
        """Risk settings used for orders: the pause level is disabled unless pausing."""
        if self.pause_on_drawdown:
            return self.risk
        return replace(self.risk, drawdown_pause_pct=Decimal("0.99"))


def run_backtest(data: BacktestData, config: BacktestConfig) -> BacktestResult:
    """Simulate every day in `data.days` and return closed trades and the equity curve."""
    return _Simulation(data, config).run()


class _Simulation:
    def __init__(self, data: BacktestData, config: BacktestConfig) -> None:
        self.data = data
        self.config = config
        self.risk = config.trading_risk()
        self.pauses: list[date] = []
        self._paused = False
        self.cash = config.capital
        self.open: dict[str, _Open] = {}
        self.closed: list[ClosedTrade] = []
        self.rejections: Counter[str] = Counter()
        self.equity: dict[date, float] = {}
        self.events: dict[str, list[CorporateEvent]] = defaultdict(list)
        for e in data.events:
            self.events[e.symbol].append(e)
        self.rows = {s: {d: i for i, d in enumerate(f.index)} for s, f in data.bars.items()}

    def run(self) -> BacktestResult:
        peak = week_start = self.config.capital
        pending: list[tuple[TradeCard, Regime]] = []
        prev: date | None = None
        for day in self.data.days:
            if prev is not None and day.isocalendar()[1] != prev.isocalendar()[1]:
                week_start = Decimal(str(self.equity[prev]))
            self._fill(day, pending)
            self._exits(day)
            equity = self.cash + self._open_value()
            if peak - equity >= self.config.risk.drawdown_pause_pct * peak and not self._paused:
                self.pauses.append(day)
            self._paused = peak - equity >= self.config.risk.drawdown_pause_pct * peak
            peak = max(peak, equity)
            self.equity[day] = float(equity)
            positions = tuple(
                OpenPosition(
                    s, None, max(Decimal(0), (o.entry_price - o.card.stop_loss) * o.card.quantity)
                )
                for s, o in self.open.items()
            )
            state = PortfolioState(equity, peak, equity - week_start, positions)
            pending = self._orders(day, state)
            prev = day
        return BacktestResult(
            tuple(self.closed),
            pd.Series(self.equity, dtype=float),
            dict(self.rejections),
            tuple(self.pauses),
        )

    def _value(self, symbol: str, day: date, column: str) -> Decimal | None:
        pos = self.rows.get(symbol, {}).get(day)
        if pos is None:
            return None
        return to_decimal(float(self.data.bars[symbol][column].iloc[pos]))

    def _fill(self, day: date, pending: list[tuple[TradeCard, Regime]]) -> None:
        for card, regime in pending:
            open_ = self._value(card.symbol, day, "open")
            if open_ is None:
                self.rejections["no_bar_on_entry"] += 1
            elif open_ > card.skip_above:
                self.rejections["gap_skip"] += 1
            elif open_ <= card.stop_loss:
                self.rejections["opened_below_stop"] += 1
            else:
                self.open[card.symbol] = _Open(
                    card, card.as_of, regime, day, open_, best_close=open_, last_close=open_
                )
                self.cash -= open_ * card.quantity

    def _exits(self, day: date) -> None:
        for symbol in list(self.open):
            o = self.open[symbol]
            close = self._value(symbol, day, "close")
            if close is None:
                continue
            high = self._value(symbol, day, "high") or close
            low = self._value(symbol, day, "low") or close
            open_ = (
                o.entry_price
                if day == o.entry_date
                else (self._value(symbol, day, "open") or close)
            )
            o.days_held += 1
            o.best_close = max(o.best_close, close)
            best_r = (o.best_close - o.entry_price) / (o.entry_price - o.card.stop_loss)
            hit = exit_fill(open_, high, low, o.card.stop_loss, o.card.target)
            if hit is not None:
                kind, price = hit
                reason = ExitReason.STOP if kind is ExitKind.STOP else ExitReason.TARGET
            elif o.days_held >= self.config.risk.time_stop_days and best_r < 1:
                reason, price = ExitReason.TIME_STOP, close
            elif o.days_held >= MAX_HOLD_DAYS:
                reason, price = ExitReason.MANUAL, close
            else:
                o.last_close = close
                continue
            self.cash += price * o.card.quantity
            self.closed.append(_close(o, day, price, reason, self.config))
            del self.open[symbol]

    def _open_value(self) -> Decimal:
        return sum((o.last_close * o.card.quantity for o in self.open.values()), Decimal(0))

    def _orders(self, day: date, state: PortfolioState) -> list[tuple[TradeCard, Regime]]:
        regime = self.data.regime.get(day)
        if regime is None:
            return []
        if not setup_allowed(self.data.setup, regime):
            if self.data.triggers.get(day):
                self.rejections["setup_not_allowed_in_regime"] += len(self.data.triggers[day])
            return []
        candidates = [
            s
            for s in (self._signal(sym, day, regime) for sym in self.data.triggers.get(day, ()))
            if s
        ]
        orders: list[tuple[TradeCard, Regime]] = []
        for signal in rank_signals(candidates):
            frame, pos = self.data.bars[signal.symbol], self.rows[signal.symbol][day]
            atr = float(frame["atr_14"].iloc[pos])
            swing = float(frame["swing_low_10"].iloc[pos])
            plan = PlanInput(signal, atr, swing, None, HOLD_DAYS[self.data.setup])
            result = plan_trade(plan, state, regime, self.risk, self.config.costs)
            if result.card is None:
                self.rejections.update(r.value for r in result.rejected)
                continue
            orders.append((result.card, regime))
            planned = OpenPosition(signal.symbol, None, result.card.risk_amount)
            state = PortfolioState(
                state.capital, state.peak_equity, state.week_pnl, (*state.positions, planned)
            )
        return orders

    def _signal(self, symbol: str, day: date, regime: Regime) -> Signal | None:
        reasons = [
            r.value
            for r in quality_reasons(
                symbol,
                universe=self.data.universe.get(day, frozenset()),
                banned=self.data.bans.get(day, frozenset()),
                surveillance=None,
                fundamentals=None,
                check_fundamentals=False,
            )
        ]
        reasons += [
            r.value
            for r in event_reasons(
                symbol, day, HOLD_DAYS[self.data.setup][1], self.events.get(symbol, [])
            )
        ]
        pos = self.rows.get(symbol, {}).get(day)
        if pos is None:
            reasons.append("no_bar")
        if reasons or pos is None:
            self.rejections.update(reasons)
            return None
        frame = self.data.bars[symbol]
        signal = Signal(
            symbol,
            day,
            self.data.setup,
            regime,
            float(frame["close"].iloc[pos]),
            features=features_at(frame, pos),
        )
        return score_signal(
            signal, ScoreInputs(nifty_ret_63=self.data.nifty_ret_63.get(day)), self.config.scoring
        )


def _close(
    o: _Open, day: date, price: Decimal, reason: ExitReason, config: BacktestConfig
) -> ClosedTrade:
    costs = round_trip_costs(o.entry_price, price, o.card.quantity, config.costs).total
    trade = Trade(
        symbol=o.card.symbol,
        setup=o.card.setup,
        entry_date=o.entry_date,
        entry_price=o.entry_price,
        quantity=o.card.quantity,
        stop_loss=o.card.stop_loss,
        target=o.card.target,
        exit_date=day,
        exit_price=to_rupees(price),
        exit_reason=reason,
        costs=costs,
    )
    return ClosedTrade(trade, o.signal_date, o.regime, o.card.score)
