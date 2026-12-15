"""Event-driven backtester (ADR 0004). Same domain rules as the live run.

Inputs are prepared up front (`BacktestData`); the loop does portfolio work only.
Signal on day T's close, orders act on T+1. See ADR 0004 for the day order.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum

import pandas as pd

from swing_edge.domain.journal.models import ExitReason, Trade
from swing_edge.domain.journal.stats import PerformanceStats, r_stats
from swing_edge.domain.market.events import CorporateEvent
from swing_edge.domain.market.models import Regime
from swing_edge.domain.risk.costs import CostModel, round_trip_costs
from swing_edge.domain.risk.engine import PlanInput, plan_trade
from swing_edge.domain.risk.exits import ExitKind, exit_fill
from swing_edge.domain.risk.models import TradeCard
from swing_edge.domain.risk.money import floor_quantity, to_decimal, to_rupees
from swing_edge.domain.risk.portfolio import OpenPosition, PortfolioState
from swing_edge.domain.risk.settings import NSE_TICK, RiskSettings
from swing_edge.domain.risk.sizing import to_tick
from swing_edge.domain.signals.event_filter import event_reasons
from swing_edge.domain.signals.models import SetupType, Signal
from swing_edge.domain.signals.quality import quality_reasons
from swing_edge.domain.signals.scoring import ScoreInputs, ScoreSettings, rank_signals, score_signal
from swing_edge.domain.signals.setups import HOLD_DAYS, setup_allowed
from swing_edge.domain.signals.trend_pullback import features_at

# ASSUMPTION (confirmed by the user 2026-12-12): without the trailing exit,
# close any trade still open after 15 trading days at that day's close.
MAX_HOLD_DAYS = 15


class ExitMode(StrEnum):
    FULL_AT_TARGET = "full_at_target"  # v1: whole position at 2R
    PARTIAL_TRAIL = "partial_trail"  # spec: book part at 2R, trail the rest


class EntryMode(StrEnum):
    OPEN = "open"  # v1: buy at the next open if it is inside the entry zone
    BUY_STOP = "buy_stop"  # buy only if the next day trades above the signal day's high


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
    remaining: int = 0  # shares still held
    quantity: int = 0  # shares bought
    partial_value: Decimal = Decimal(0)  # proceeds of the part sold at the target
    trail: Decimal | None = None  # trailing stop, set once the partial is booked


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
    exit_mode: ExitMode = ExitMode.FULL_AT_TARGET
    partial_fraction: Decimal = Decimal("0.5")  # share sold at the target in PARTIAL_TRAIL
    trail_atr_mult: Decimal = Decimal(2)  # spec: 2x ATR trailing stop
    max_hold_days: int = MAX_HOLD_DAYS
    entry_mode: EntryMode = EntryMode.OPEN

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
                    s, None, max(Decimal(0), (o.entry_price - o.card.stop_loss) * o.quantity)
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
            price = self._entry_price(card, day)
            if price is None:
                continue
            qty = self._entry_quantity(card, price)
            if qty < 1:  # a fill above the zone shrank a one-share order to nothing
                self.rejections["zero_quantity_at_fill"] += 1
                continue
            self.open[card.symbol] = _Open(
                card,
                card.as_of,
                regime,
                day,
                price,
                best_close=price,
                last_close=price,
                remaining=qty,
                quantity=qty,
            )
            self.cash -= price * qty

    def _entry_price(self, card: TradeCard, day: date) -> Decimal | None:
        """Fill price, or None (and a counted reason) when the order does not fill."""
        open_ = self._value(card.symbol, day, "open")
        price = open_
        if open_ is not None and self.config.entry_mode is EntryMode.BUY_STOP:
            level = self._stop_level(card)
            high = self._value(card.symbol, day, "high")
            if level is None or high is None or high < level:
                self.rejections["no_trigger"] += 1  # the order expires unfilled
                return None
            price = max(open_, level)
        if price is None:
            self.rejections["no_bar_on_entry"] += 1
        elif price > card.skip_above:
            self.rejections["gap_skip"] += 1
        elif price <= card.stop_loss:
            self.rejections["opened_below_stop"] += 1
        else:
            return price
        return None

    def _stop_level(self, card: TradeCard) -> Decimal | None:
        """One tick above the signal day's high (a buy-stop order placed after the close)."""
        high = self._value(card.symbol, card.as_of, "high")
        return None if high is None else to_tick(high, up=True) + NSE_TICK

    def _entry_quantity(self, card: TradeCard, price: Decimal) -> int:
        """Never more risk than the card: a fill above the zone top buys fewer shares."""
        if price <= card.entry_high:
            return card.quantity
        risk = (card.entry_high - card.stop_loss) * card.quantity
        return min(card.quantity, floor_quantity(risk / (price - card.stop_loss)))

    def _exits(self, day: date) -> None:
        for symbol in list(self.open):
            o = self.open[symbol]
            close = self._value(symbol, day, "close")
            if close is None:
                continue
            high = self._value(symbol, day, "high") or close
            low = self._value(symbol, day, "low") or close
            first_day = day == o.entry_date
            open_ = o.entry_price if first_day else (self._value(symbol, day, "open") or close)
            o.days_held += 1
            o.best_close = max(o.best_close, close)
            done = (
                self._trail_exit(o, day, open_, low, close)
                if o.trail is not None
                else self._first_exit(o, day, open_, high=high, low=low, close=close)
            )
            if done is None:
                o.last_close = close
                continue
            price, reason = done
            self.cash += price * o.remaining
            self.closed.append(_close(o, day, price, reason, self.config))
            del self.open[symbol]

    def _first_exit(
        self, o: _Open, day: date, open_: Decimal, *, high: Decimal, low: Decimal, close: Decimal
    ) -> tuple[Decimal, ExitReason] | None:
        """Before any partial: stop, target, time stop or max hold. None = keep holding."""
        hit = exit_fill(open_, high, low, o.card.stop_loss, o.card.target)
        if hit is not None and hit[0] is ExitKind.STOP:
            return hit[1], ExitReason.STOP
        if hit is not None:
            if self.config.exit_mode is ExitMode.FULL_AT_TARGET or not self._book_partial(
                o, hit[1]
            ):
                return hit[1], ExitReason.TARGET
            o.trail = max(o.card.stop_loss, close - self.config.trail_atr_mult * self._atr(o, day))
            return None
        best_r = (o.best_close - o.entry_price) / (o.entry_price - o.card.stop_loss)
        if o.days_held >= self.config.risk.time_stop_days and best_r < 1:
            return close, ExitReason.TIME_STOP
        if o.days_held >= self.config.max_hold_days:
            return close, ExitReason.MANUAL
        return None

    def _trail_exit(
        self, o: _Open, day: date, open_: Decimal, low: Decimal, close: Decimal
    ) -> tuple[Decimal, ExitReason] | None:
        """After the partial: trailing stop (gap fills at the open) or max hold."""
        trail = o.trail or o.card.stop_loss
        if open_ <= trail:
            return open_, ExitReason.TRAIL_STOP
        if low <= trail:
            return trail, ExitReason.TRAIL_STOP
        if o.days_held >= self.config.max_hold_days:
            return close, ExitReason.MANUAL
        o.trail = max(trail, close - self.config.trail_atr_mult * self._atr(o, day))
        return None

    def _book_partial(self, o: _Open, price: Decimal) -> bool:
        """Sell `partial_fraction` at the target; False if the position is too small to split."""
        part = int(o.remaining * self.config.partial_fraction)
        if part < 1 or part >= o.remaining:
            return False
        o.partial_value = price * part
        o.remaining -= part
        self.cash += price * part
        return True

    def _atr(self, o: _Open, day: date) -> Decimal:
        return self._value(o.card.symbol, day, "atr_14") or (o.entry_price - o.card.stop_loss)

    def _open_value(self) -> Decimal:
        return sum((o.last_close * o.remaining for o in self.open.values()), Decimal(0))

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
    """One record per position; a partial exit shows as the average exit price."""
    qty = o.quantity
    exit_price = (o.partial_value + price * o.remaining) / qty
    costs = round_trip_costs(o.entry_price, exit_price, qty, config.costs).total
    if o.partial_value:  # the second sale pays its own depository charge
        costs += to_rupees(config.costs.dp_charge_per_sell * (1 + config.costs.gst_rate))
    trade = Trade(
        symbol=o.card.symbol,
        setup=o.card.setup,
        entry_date=o.entry_date,
        entry_price=o.entry_price,
        quantity=qty,
        stop_loss=o.card.stop_loss,
        target=o.card.target,
        exit_date=day,
        exit_price=to_rupees(exit_price),
        exit_reason=reason,
        costs=costs,
    )
    return ClosedTrade(trade, o.signal_date, o.regime, o.card.score)
