"""Use case: plain reasons for each line of a rebalance card (Phase 2 step 7)."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta

import pandas as pd

from swing_edge.application.ports.repositories import (
    EventRepository,
    NewsRepository,
    PriceRepository,
    UniverseRepository,
)
from swing_edge.application.use_cases.alerts import momentum_ranks
from swing_edge.application.use_cases.paper import adjusted_closes
from swing_edge.domain.ai.explainer import Action, LineFacts, explain
from swing_edge.domain.market.news import NewsItem, material
from swing_edge.domain.portfolio.momentum import MomentumParams, momentum_scores
from swing_edge.domain.portfolio.rebalance import RebalanceCard

YEAR = 252
HIGH_MIN_DAYS = 120  # a 52-week high needs at least half a year of closes
VOL_DAYS = 60
LOOK_DAYS = 30


@dataclass(frozen=True, slots=True)
class ExplainStores:
    prices: PriceRepository
    universe: UniverseRepository
    news: NewsRepository
    events: EventRepository


def card_reasons(
    card: RebalanceCard, stores: ExplainStores, params: MomentumParams
) -> dict[str, str]:
    """Symbol -> reason, for every sell, buy and keep on the card."""
    day = card.as_of
    actions = {line.symbol: Action.SELL for line in card.sells}
    actions |= {line.symbol: Action.BUY for line in card.buys}
    actions |= dict.fromkeys(card.keeps, Action.KEEP)
    ranks = momentum_ranks(stores.prices, stores.universe, day, params)
    stats = _price_facts(adjusted_closes(stores.prices, set(actions), day), params)
    news = material(stores.news.news_for(set(actions), day - timedelta(days=LOOK_DAYS), day))
    events = [
        e
        for e in stores.events.events_between(
            day + timedelta(days=1), day + timedelta(days=LOOK_DAYS)
        )
        if e.known_from <= day and e.symbol in actions
    ]
    out = {}
    for s, action in actions.items():
        mine = [i for i in news if i.symbol == s]
        nxt = min((e for e in events if e.symbol == s), key=lambda e: e.event_date, default=None)
        momentum, below, vol = stats.get(s, (None, None, None))
        out[s] = explain(
            LineFacts(
                s, action, ranks.get(s), len(ranks), params.buffer_rank, momentum, below, vol,
                len(mine), _mood(mine), (nxt.event_date, nxt.kind.value) if nxt else None,
            )
        )  # fmt: skip
    return out


def reasons_text(card: RebalanceCard, reasons: Mapping[str, str]) -> str:
    """Telegram / CLI text: sells, then buys, then keeps."""
    order = [line.symbol for line in card.sells] + [line.symbol for line in card.buys]
    order += list(card.keeps)
    lines = [f"Why, for the {card.as_of} card (computed facts):"]
    lines += [f"- {s}: {reasons[s]}" for s in order if s in reasons]
    return "\n".join(lines)


def _price_facts(
    closes: pd.DataFrame, params: MomentumParams
) -> dict[str, tuple[float | None, float | None, float | None]]:
    if closes.empty:
        return {}
    momentum = momentum_scores(closes, params).iloc[-1]
    high = closes.rolling(YEAR, min_periods=HIGH_MIN_DAYS).max().iloc[-1]
    below = 1 - closes.iloc[-1] / high
    vol = closes.pct_change(fill_method=None).rolling(VOL_DAYS).std().iloc[-1] * math.sqrt(YEAR)
    return {
        str(s): (_opt(momentum.get(s)), _opt(below.get(s)), _opt(vol.get(s)))
        for s in closes.columns
    }


def _opt(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]  # pandas cells are loosely typed
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def _mood(items: list[NewsItem]) -> float | None:
    scored = [i.sentiment.score for i in items if i.sentiment is not None]
    return sum(scored) / len(scored) if scored else None
