"""Use case: the v3 paper account (ADR 0011), replayed from the rules each time.

There is no live state to corrupt: every run replays the one v3 simulator over real data,
day by day from the account's start, so the answer is what paper trading would have done
(signals from a close, fills at the next open, gaps at the open). Exits always run; the
Start/Stop switch only blocks new buys. It places no orders: real trades are suggestions.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

import pandas as pd

from swing_edge.application.backtest.chance import (
    ChanceConfig,
    ChanceData,
    ChanceHolding,
    ChanceOrder,
    ChanceTrade,
    run_chance,
)
from swing_edge.application.backtest.chance_data import chance_data_for, leader_scores
from swing_edge.application.backtest.prepare import Stores, prepare_backtest_data
from swing_edge.application.ports.repositories import (
    ChanceAccount,
    ChancePaperRepository,
    SurveillanceRepository,
)
from swing_edge.application.use_cases.paper import restricted_on
from swing_edge.domain.ai.lanes import LaneSummary, summarize_lane
from swing_edge.domain.chance.paper import off_days
from swing_edge.domain.chance.spec import ChanceSpec, baseline_spec

LANE = "v3_chance"  # the lane tag on lane tables and the dashboard


@dataclass(frozen=True, slots=True)
class ChanceBook:
    as_of: date
    capital: Decimal
    cash: Decimal
    equity: Decimal  # cash plus holdings marked at the last close
    holdings: tuple[ChanceHolding, ...]
    pending: tuple[ChanceOrder, ...]  # the card: buys for the next open
    trades: tuple[ChanceTrade, ...]  # closed trades
    equity_curve: pd.Series  # rupees, one point a day
    rejections: Mapping[str, int]
    enabled: bool  # the Start/Stop switch now
    days: int = 0  # trading days replayed since the start; 0 = no price data yet

    @property
    def return_pct(self) -> float:
        return float(self.equity / self.capital - 1) if self.capital else 0.0


def run_paper_lane(
    account: ChanceAccount,
    switches: Sequence[tuple[date, bool]],
    data: ChanceData,
    restricted: Mapping[date, frozenset[str]],
    spec: ChanceSpec | None = None,
) -> ChanceBook:
    """Replay `data` (days from the account start) with the switch and ASM/GSM blocks."""
    rule = (spec or _default_spec()).exit_rule()
    no_buy = {
        d: frozenset(data.no_buy.get(d, frozenset())) | restricted.get(d, frozenset())
        for d in data.days
    }
    replay = replace(data, no_buy=no_buy, off_days=off_days(data.days, switches))
    result = run_chance(replay, ChanceConfig(rule=rule, capital=account.capital))
    last = data.days[-1] if data.days else account.started_on
    equity = (
        Decimal(str(result.equity.iloc[-1])).quantize(Decimal("0.01"))
        if not result.equity.empty
        else account.capital
    )
    enabled = switches[-1][1] if switches else True
    return ChanceBook(
        last,
        account.capital,
        result.cash if data.days else account.capital,
        equity,
        result.holdings,
        result.pending,
        result.trades,
        result.equity,
        result.rejections,
        enabled,
        len(data.days),
    )


def chance_book(
    repo: ChancePaperRepository,
    stores: Stores,
    sectors: Mapping[str, str],
    surveillance: SurveillanceRepository | None,
    spec: ChanceSpec | None = None,
) -> ChanceBook | None:
    """The v3 paper book at the latest close; None without an account or price data."""
    account, latest = repo.account(), stores.prices.latest_trade_date()
    if account is None or latest is None:
        return None
    chosen = spec or _default_spec()
    data = prepare_backtest_data(stores, account.started_on, latest)
    chance = chance_data_for(data, chosen, leader_scores(data), sectors)
    restricted = {d: restricted_on(surveillance, d) for d in chance.days}
    return run_paper_lane(account, repo.switches(), chance, restricted, chosen)


def _default_spec() -> ChanceSpec:
    return baseline_spec()


def lane_summary(book: ChanceBook | None) -> LaneSummary:
    """The v3 paper lane as one row of the lane compare table (same maths as the others)."""
    if book is None or book.equity_curve.empty:
        return summarize_lane(
            "v3 chance (paper)", pd.Series(dtype=float), pd.Series(dtype=float), []
        )
    curve = book.equity_curve / float(book.capital)
    returns = [float(t.pnl / (t.entry_price * t.quantity)) for t in book.trades]
    return summarize_lane("v3 chance (paper)", curve, pd.Series(dtype=float), returns)
