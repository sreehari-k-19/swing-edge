"""Use cases: v2 momentum paper trading (Gate C). Same selection and sizing as the backtest.

Month-end close: `make_card` plans sells/buys. Next trading day: `fill_card` fills the
pending card at that day's real open with full costs. No real orders, ever.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

import pandas as pd

from swing_edge.application.backtest.momentum import MomentumConfig
from swing_edge.application.ports.repositories import (
    IndexRepository,
    JournalRepository,
    PaperPosition,
    PaperRepository,
    PriceRepository,
    SurveillanceRepository,
    UniverseRepository,
)
from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.core.log import get_logger
from swing_edge.domain.journal.fills import Fill, average_slippage_bps
from swing_edge.domain.portfolio.gate_c import GateCCheck, gate_c_v2
from swing_edge.domain.portfolio.momentum import MomentumParams, momentum_scores
from swing_edge.domain.portfolio.paper_trades import PaperFill, Side
from swing_edge.domain.portfolio.rebalance import (
    RebalanceCard,
    buy_quantity,
    month_ends_due,
    plan_rebalance,
)
from swing_edge.domain.risk.costs import CostModel, side_costs
from swing_edge.domain.risk.money import to_decimal

HISTORY = timedelta(days=400)  # calendar days of closes for a 6-month score

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class FillReport:
    card_date: date
    filled_on: date
    sold: int
    bought: int
    skipped: tuple[str, ...]
    cash: Decimal


@dataclass(frozen=True, slots=True)
class PaperStatus:
    as_of: date
    capital: Decimal
    cash: Decimal
    equity: Decimal
    positions: tuple[tuple[str, int, Decimal], ...]  # symbol, quantity, last close

    @property
    def return_pct(self) -> float:
        return float(self.equity / self.capital - 1) if self.capital else 0.0


def make_card(
    day: date,
    *,
    prices: PriceRepository,
    universe: UniverseRepository,
    indices: IndexRepository,
    paper: PaperRepository,
    params: MomentumParams,
    costs: CostModel,
    surveillance: SurveillanceRepository | None = None,
) -> RebalanceCard:
    account = paper.account()
    if account is None:
        raise ValueError("paper account not opened: run `swing-edge paper init`")
    held = paper.positions()
    members = set(universe.members_on(day))
    closes = adjusted_closes(prices, members | set(held), day)
    scores = momentum_scores(closes, params)
    row = (
        scores.iloc[-1] if not scores.empty and scores.index[-1] == day else pd.Series(dtype=float)
    )
    regime = regime_history(indices, day, day).by_day.get(day)
    last_row = closes.ffill().iloc[-1] if not closes.empty else pd.Series(dtype=float)
    last = {str(s): to_decimal(float(v)) for s, v in last_row.items() if pd.notna(v)}
    card = plan_rebalance(
        day,
        row,
        universe=members,
        holdings={s: p.quantity for s, p in held.items()},
        closes=last,
        cash=account.cash,
        params=params,
        costs=costs,
        regime=regime.value if regime else None,
        restricted=restricted_on(surveillance, day),
    )
    paper.save_card(card)
    log.info("rebalance_card", day=str(day), sells=len(card.sells), buys=len(card.buys))
    return card


def fill_card(
    day: date, *, prices: PriceRepository, paper: PaperRepository, costs: CostModel
) -> FillReport | None:
    """Fill the pending card at the open of the first trading day after it (spec: T+1 open).

    `day` is the latest data day; a missed run still fills at the T+1 open, as the backtest.
    None if nothing to do.
    """
    card, account = paper.pending_card(), paper.account()
    if card is None or account is None or card.as_of >= day:
        return None
    after = prices.trade_dates(card.as_of + timedelta(days=1), day)
    if not after:
        return None
    day = min(after)
    held, cash = dict(paper.positions()), account.cash
    skipped: list[str] = []
    fills: list[PaperFill] = []
    sold = bought = 0
    for line in card.sells:
        price, pos = _open(prices, line.symbol, day), held.get(line.symbol)
        if price is None or pos is None:
            skipped.append(f"sell {line.symbol}")
            continue
        qty = min(line.quantity, pos.quantity)
        cost = side_costs(price, qty, costs, buy=False)
        cash += price * qty - cost
        fills.append(PaperFill(day, card.as_of, line.symbol, Side.SELL, qty, price, cost))
        left = pos.quantity - qty
        if left:
            held[line.symbol] = PaperPosition(pos.symbol, left, pos.entry_date, pos.entry_price)
        else:
            del held[line.symbol]
        sold += 1
    for line in card.buys:
        price = _open(prices, line.symbol, day)
        qty = (
            0
            if price is None
            else min(line.quantity, buy_quantity(price * line.quantity * 2, cash, price, costs))
        )
        if price is None or qty < 1:
            skipped.append(f"buy {line.symbol}")
            continue
        cost = side_costs(price, qty, costs, buy=True)
        cash -= price * qty + cost
        fills.append(PaperFill(day, card.as_of, line.symbol, Side.BUY, qty, price, cost))
        held[line.symbol] = PaperPosition(line.symbol, qty, day, price)
        bought += 1
    paper.save_state(cash, list(held.values()), fills)
    paper.mark_filled(card.as_of, day)
    log.info("rebalance_filled", card=str(card.as_of), day=str(day), sold=sold, bought=bought)
    return FillReport(card.as_of, day, sold, bought, tuple(skipped), cash)


@dataclass(frozen=True, slots=True)
class DueRebalance:
    card: RebalanceCard
    caught_up: bool  # the month-end run was missed; card made from that day's data
    fill: FillReport | None  # catch-up cards are filled at once, at the T+1 open

    @property
    def text(self) -> str:
        if not self.caught_up:
            return self.card.text()
        filled = f"filled at the {self.fill.filled_on} open" if self.fill else "not filled yet"
        note = (
            f"Catch-up: the {self.card.as_of} month-end run was missed. Card made from that "
            f"day's data and {filled} (as the backtest)."
        )
        return f"{note}\n{self.card.text()}"


def rebalance_due(
    latest: date,
    *,
    prices: PriceRepository,
    universe: UniverseRepository,
    indices: IndexRepository,
    paper: PaperRepository,
    params: MomentumParams,
    costs: CostModel,
    surveillance: SurveillanceRepository | None = None,
) -> DueRebalance | None:
    """Make the month-end card if one is due, including a missed one (then fill it at once)."""
    account = paper.account()
    if account is None:
        return None
    last = paper.latest_card()
    after = max(account.started_on - timedelta(days=1), last[0].as_of if last else date.min)
    ends = month_ends_due(prices.trade_dates(after + timedelta(days=1), latest), after=after)
    if not ends:
        return None
    if len(ends) > 1:
        log.warning("month_ends_skipped", skipped=[str(d) for d in ends[:-1]], used=str(ends[-1]))
    day = ends[-1]
    card = make_card(
        day,
        prices=prices,
        universe=universe,
        indices=indices,
        paper=paper,
        params=params,
        costs=costs,
        surveillance=surveillance,
    )
    if day == latest:
        return DueRebalance(card, caught_up=False, fill=None)
    log.warning("month_end_caught_up", card=str(day), latest=str(latest))
    fill = fill_card(latest, prices=prices, paper=paper, costs=costs)
    return DueRebalance(card, caught_up=True, fill=fill)


def paper_status(paper: PaperRepository, prices: PriceRepository) -> PaperStatus | None:
    account = paper.account()
    day = prices.latest_trade_date()
    if account is None or day is None:
        return None
    closes = prices.closes_on(day)
    rows = []
    equity = account.cash
    for s, p in sorted(paper.positions().items()):
        last = to_decimal(closes[s]) if s in closes else p.entry_price
        equity += last * p.quantity
        rows.append((s, p.quantity, last))
    return PaperStatus(day, account.capital, account.cash, equity, tuple(rows))


def _open(prices: PriceRepository, symbol: str, day: date) -> Decimal | None:
    candles = prices.get_candles(symbol, day, day)
    return to_decimal(candles[0].open) if candles else None


def adjusted_closes(prices: PriceRepository, symbols: set[str], day: date) -> pd.DataFrame:
    series = {}
    for s in sorted(symbols):
        candles = prices.get_candles(s, day - HISTORY, day, adjusted=True)
        if candles:
            series[s] = pd.Series({c.trade_date: c.close for c in candles}, dtype=float)
    return pd.DataFrame(series).sort_index()


def mark_equity(paper: PaperRepository, prices: PriceRepository) -> PaperStatus | None:
    """Save today's paper equity (the Gate C equity curve)."""
    status = paper_status(paper, prices)
    if status is not None:
        paper.record_equity(status.as_of, status.equity, status.cash)
    return status


@dataclass(frozen=True, slots=True)
class PaperReport:
    start: date
    end: date
    months: float
    paper_return: float
    backtest_return: float
    benchmark_return: float
    slippage_bps: float | None
    fills: int
    checks: tuple[GateCCheck, ...]


def gate_c_backtest_config(paper: PaperRepository) -> MomentumConfig:
    """Gate C backtest settings: v2 rules at the paper account's own capital.

    Share counts round down, so capital changes results (Rs 1 lakh vs 10 lakh: about
    -1.6 points a year, 2016-2026); comparing different capitals would show a false gap.
    """
    account = paper.account()
    if account is None:
        log.warning("gate_c_no_paper_account", fallback="default capital")
        return MomentumConfig()
    return MomentumConfig(capital=account.capital)


def paper_report(
    paper: PaperRepository,
    journal: JournalRepository,
    backtest_equity: pd.Series,
    benchmark: pd.Series,
) -> PaperReport | None:
    """Paper vs the backtest (same rules, same days) vs Nifty 200, plus real-fill slippage.

    `backtest_equity` and `benchmark` must cover the paper period (the caller runs them).
    """
    curve = paper.equity_curve()
    if len(curve) < 2:  # noqa: PLR2004 - a return needs two points
        return None
    days = sorted(curve)
    start, end = days[0], days[-1]
    paper_ret = float(curve[end] / curve[start] - 1)
    bt_ret = _period_return(backtest_equity, start, end)
    bench_ret = _period_return(benchmark, start, end)
    refs = _card_refs(paper)
    pairs = [
        (f, refs[(f.card_date, f.symbol)])
        for f in journal.fills()
        if (f.card_date, f.symbol) in refs
    ]
    slippage = average_slippage_bps(pairs)
    months = (end - start).days / 30.44
    followed = rule_following(paper.cards(), journal.fills())
    checks = tuple(gate_c_v2(months, paper_ret, bt_ret, slippage, followed, _max_drawdown(curve)))
    return PaperReport(
        start, end, months, paper_ret, bt_ret, bench_ret, slippage, len(pairs), checks
    )


def rule_following(cards: Sequence[RebalanceCard], fills: Sequence[Fill]) -> float | None:
    """Share of card lines matched by a real fill: same stock, side, exact quantity, after the card.

    Missed lines count as failures; fills with no card line count as failures too.
    None when no real fills are logged (nothing to judge).
    """
    if not fills:
        return None
    lines = {
        (card.as_of, c.symbol, side, c.quantity)
        for card in cards
        for side, group in (("sell", card.sells), ("buy", card.buys))
        for c in group
    }
    done = {(f.card_date, f.symbol, f.side, f.quantity) for f in fills if f.card_date}
    matched = len(lines & done)
    total = len(lines | done) + sum(1 for f in fills if not f.card_date)
    return matched / total if total else None


def _max_drawdown(curve: Mapping[date, Decimal]) -> float:
    peak, worst = Decimal(0), 0.0
    for day in sorted(curve):
        peak = max(peak, curve[day])
        if peak > 0:
            worst = max(worst, float(1 - curve[day] / peak))
    return worst


def _period_return(series: pd.Series, start: date, end: date) -> float:
    window = series[(series.index >= start) & (series.index <= end)]
    if len(window) < 2:  # noqa: PLR2004
        return 0.0
    return float(window.iloc[-1] / window.iloc[0] - 1)


def _card_refs(paper: PaperRepository) -> dict[tuple[date | None, str], Decimal]:
    return {
        (card.as_of, c.symbol): c.ref_price
        for card in paper.cards()
        for c in (*card.sells, *card.buys)
    }


def restricted_on(surveillance: SurveillanceRepository | None, day: date) -> frozenset[str]:
    """Stocks on NSE's ASM/GSM lists on `day`: never newly bought (risk rule, live only)."""
    if surveillance is None:
        return frozenset()
    symbols = surveillance.symbols_on(day)
    if symbols is None:
        log.warning("surveillance_unknown", day=str(day), effect="no stocks skipped")
        return frozenset()
    return frozenset(symbols)
