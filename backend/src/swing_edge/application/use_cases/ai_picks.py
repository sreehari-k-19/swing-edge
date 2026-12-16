"""Use case: monthly AI pick list and its paper scorecard (ADR 0008)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from swing_edge.application.ports.models import PickListRepository, TradePicker
from swing_edge.application.ports.repositories import (
    EventRepository,
    IndexRepository,
    NewsRepository,
    PriceRepository,
    SurveillanceRepository,
    UniverseRepository,
)
from swing_edge.application.use_cases.alerts import momentum_ranks
from swing_edge.application.use_cases.paper import adjusted_closes, restricted_on
from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.ai.news_check import prompt_hash
from swing_edge.domain.ai.picks import (
    N_PICKS,
    PICK_EXIT,
    POOL_SIZE,
    AdviceGroup,
    AiPickList,
    PickFacts,
    PickPeriod,
    advice_summary,
    build_picks_prompt,
    scorecard,
)
from swing_edge.domain.market.news import SentimentLabel, material
from swing_edge.domain.portfolio.momentum import MomentumParams, momentum_scores
from swing_edge.domain.portfolio.rebalance import buy_cost_rate
from swing_edge.domain.risk.costs import CostModel

MONTH, QUARTER, YEAR = 21, 63, 252
NEWS_DAYS, EVENT_DAYS = 90, 30
TURNOVER_SHORT, TURNOVER_LONG = 20, 60

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class PickStores:
    prices: PriceRepository
    universe: UniverseRepository
    indices: IndexRepository
    news: NewsRepository
    events: EventRepository
    lists: PickListRepository
    surveillance: SurveillanceRepository | None = None  # ASM/GSM: never in the pool


def pick_facts(day: date, stores: PickStores, params: MomentumParams) -> list[PickFacts]:
    """Facts for the momentum top 40 on `day`, from data known at that close."""
    ranks = momentum_ranks(stores.prices, stores.universe, day, params)
    restricted = restricted_on(stores.surveillance, day)
    ordered = [s for s, _ in sorted(ranks.items(), key=lambda kv: kv[1])]
    pool = [s for s in ordered if s not in restricted][:POOL_SIZE]
    skipped = [s for s in ordered[:POOL_SIZE] if s in restricted]
    if skipped:
        log.info("pool_skipped_surveillance", day=str(day), symbols=skipped)
    if not pool:
        return []
    closes = adjusted_closes(stores.prices, set(pool), day)
    price = _price_facts(closes, params)
    trend = _turnover_trend(stores.prices, set(pool), day)
    news = material(stores.news.news_for(set(pool), day - timedelta(days=NEWS_DAYS), day))
    events = [
        e
        for e in stores.events.events_between(
            day + timedelta(days=1), day + timedelta(days=EVENT_DAYS)
        )
        if e.known_from <= day
    ]
    out = []
    for s in pool:
        mine = [i for i in news if i.symbol == s]
        scored = [i.sentiment for i in mine if i.sentiment is not None]
        nxt = min((e for e in events if e.symbol == s), key=lambda e: e.event_date, default=None)
        r1, r3, mom, below, vol, dd = price.get(s, (None,) * 6)
        out.append(
            PickFacts(
                s, ranks[s], r1, r3, mom, below, vol, dd, trend.get(s), len(mine),
                sum(1 for x in scored if x.label is SentimentLabel.NEGATIVE),
                sum(x.score for x in scored) / len(scored) if scored else None,
                (nxt.event_date, nxt.kind.value) if nxt else None,
            )
        )  # fmt: skip
    return out


def make_pick_list(
    day: date,
    stores: PickStores,
    pickers: Sequence[TradePicker],
    params: MomentumParams,
    n: int = N_PICKS,
) -> AiPickList | None:
    """Ask the pickers in order; reuse today's saved list when the facts are unchanged."""
    facts = pick_facts(day, stores, params)
    if not facts:
        return None
    regime_value = regime_history(stores.indices, day - timedelta(days=14), day).by_day.get(day)
    regime = regime_value.value if regime_value is not None else None
    prompt = build_picks_prompt(day, regime, facts, n)
    key = prompt_hash(prompt)
    saved = stores.lists.get(day)
    if saved is not None and saved.prompt_hash == key:
        return saved
    pool = [f.symbol for f in facts]
    for picker in pickers:
        try:
            picks = picker.pick(prompt, pool, n)
        except DataSourceError as exc:
            log.warning("picker_failed", picker=picker.name, error=str(exc))
            continue
        result = AiPickList(day, regime, picks, picker.name, key)
        stores.lists.save(result)
        return result
    return None


def round_trip_rate(costs: CostModel) -> float:
    """Variable buy + sell cost as a share of value (stamp duty on the buy only)."""
    return float(2 * buy_cost_rate(costs) - costs.stamp_duty_rate)


@dataclass(frozen=True, slots=True)
class PickScorecard:
    periods: tuple[PickPeriod, ...]
    equity: pd.Series  # AI picks, starting at 1
    benchmark: pd.Series  # Nifty 200 over the same span, starting at 1
    advice: tuple[AdviceGroup, ...] = ()  # how each kind of AI advice turned out (option A)


def pick_scorecard(stores: PickStores, costs: CostModel, benchmark: str) -> PickScorecard:
    lists = stores.lists.all()
    last = stores.prices.latest_trade_date()
    if not lists or last is None:
        return PickScorecard((), pd.Series(dtype=float), pd.Series(dtype=float))
    first = lists[0].as_of
    days = sorted(stores.prices.trade_dates(first, last))
    symbols = {p.symbol for pl in lists for p in pl.picks}
    opens, closes = _panels(stores.prices, symbols, first, last)
    entries = [(pl.as_of, tuple(p.symbol for p in pl.picks)) for pl in lists]
    periods, equity = scorecard(
        entries,
        opens,
        closes,
        days,
        round_trip_cost=round_trip_rate(costs),
        exit_rule=PICK_EXIT,
    )
    bars = stores.indices.get_bars(benchmark, first, last)
    index = pd.Series([b.close for b in bars], index=[b.trade_date for b in bars], dtype=float)
    bench = index / index.iloc[0] if not index.empty else index
    return PickScorecard(tuple(periods), equity, bench, tuple(advice_summary(lists, periods)))


def _panels(
    prices: PriceRepository, symbols: set[str], start: date, end: date
) -> tuple[pd.DataFrame, pd.DataFrame]:
    opens, closes = {}, {}
    for s in sorted(symbols):
        candles = prices.get_candles(s, start, end, adjusted=True)
        opens[s] = pd.Series({c.trade_date: c.open for c in candles}, dtype=float)
        closes[s] = pd.Series({c.trade_date: c.close for c in candles}, dtype=float)
    return pd.DataFrame(opens).sort_index(), pd.DataFrame(closes).sort_index()


def _price_facts(
    closes: pd.DataFrame, params: MomentumParams
) -> dict[str, tuple[float | None, ...]]:
    if closes.empty:
        return {}
    last = closes.iloc[-1]
    recent = closes.iloc[-QUARTER:]
    stats = {
        "r1": last / closes.shift(MONTH).iloc[-1] - 1,
        "r3": last / closes.shift(QUARTER).iloc[-1] - 1,
        "mom": momentum_scores(closes, params).iloc[-1],
        "below": 1 - last / closes.rolling(YEAR, min_periods=YEAR // 2).max().iloc[-1],
        "vol": closes.pct_change(fill_method=None).rolling(60).std().iloc[-1] * math.sqrt(YEAR),
        "dd": (recent / recent.cummax() - 1).min(),
    }
    keys = ("r1", "r3", "mom", "below", "vol", "dd")
    return {str(s): tuple(_opt(stats[k].get(s)) for k in keys) for s in closes.columns}


def _turnover_trend(prices: PriceRepository, symbols: set[str], day: date) -> dict[str, float]:
    raw = prices.load_frame(day - timedelta(days=100), day)
    raw = raw[raw["symbol"].isin(symbols)]
    if raw.empty:
        return {}
    panel = raw.pivot_table(index="trade_date", columns="symbol", values="turnover").sort_index()
    short = panel.iloc[-TURNOVER_SHORT:].mean()
    long = panel.iloc[-TURNOVER_LONG:].mean()
    ratio = (short / long).dropna()
    return {str(s): float(v) for s, v in ratio.items() if v > 0}


def _opt(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]  # pandas cells are loosely typed
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number
