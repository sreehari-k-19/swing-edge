"""Use case: AI veto of a v2 card and its paper scorecard (ADR 0013).

The model may only mark card stocks "skip". Plain v2 holdings and the holdings left after
the vetoes go through the same simulator, so the lanes differ only by the vetoes.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from swing_edge.application.ports.models import Vetoer, VetoRepository
from swing_edge.application.use_cases.ai_picks import PickStores, pick_facts, round_trip_rate
from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.ai.news_check import prompt_hash
from swing_edge.domain.ai.picks import fact_line
from swing_edge.domain.ai.veto import (
    LaneResult,
    VetoEffect,
    VetoList,
    build_veto_prompt,
    veto_effect,
    veto_scorecards,
)
from swing_edge.domain.portfolio.momentum import MomentumParams
from swing_edge.domain.portfolio.rebalance import RebalanceCard
from swing_edge.domain.risk.costs import CostModel

log = get_logger(__name__)


def card_holdings(card: RebalanceCard) -> tuple[str, ...]:
    """The stocks held after the card: new buys plus keeps."""
    return tuple(line.symbol for line in card.buys) + tuple(card.keeps)


def make_vetoes(
    card: RebalanceCard,
    stores: PickStores,
    repo: VetoRepository,
    vetoers: Sequence[Vetoer],
    params: MomentumParams,
) -> VetoList | None:
    """Ask the vetoers in order; reuse a saved list when the facts are unchanged.

    Only card stocks with facts (momentum top 40, not under surveillance) can be vetoed.
    """
    day = card.as_of
    held = set(card_holdings(card))
    facts = [f for f in pick_facts(day, stores, params) if f.symbol in held]
    if not facts:
        return None
    regime_value = regime_history(stores.indices, day - timedelta(days=14), day).by_day.get(day)
    regime = regime_value.value if regime_value is not None else None
    ordered = sorted(facts, key=lambda f: f.rank)
    prompt = build_veto_prompt(day, regime, [fact_line(f) for f in ordered])
    key = prompt_hash(prompt)
    saved = repo.get(day)
    if saved is not None and saved.prompt_hash == key:
        return saved
    symbols = [f.symbol for f in ordered]
    for vetoer in vetoers:
        try:
            vetoes = vetoer.veto(prompt, symbols)
        except DataSourceError as exc:
            log.warning("vetoer_failed", vetoer=vetoer.name, error=str(exc))
            continue
        result = VetoList(day, vetoes, vetoer.name, key)
        repo.save(result)
        return result
    return None


@dataclass(frozen=True, slots=True)
class VetoScorecard:
    plain: LaneResult  # v2 holdings, only cards the AI answered for
    vetoed: LaneResult  # the same minus the vetoes
    effect: VetoEffect
    first_fill: date | None
    benchmark: pd.Series  # Nifty 200 over the same span, starting at 1


def veto_scorecard(
    cards: Sequence[RebalanceCard],
    repo: VetoRepository,
    stores: PickStores,
    costs: CostModel,
    benchmark: str,
) -> VetoScorecard:
    """Plain v2 vs v2 minus vetoes. Cards the AI did not answer for count in neither lane."""
    saved = {v.as_of: frozenset(x.symbol for x in v.vetoes) for v in repo.all()}
    answered = [c for c in cards if c.as_of in saved]
    last = stores.prices.latest_trade_date()
    empty = LaneResult((), pd.Series(dtype=float))
    if not answered or last is None:
        return VetoScorecard(empty, empty, veto_effect((), {}), None, pd.Series(dtype=float))
    first = answered[0].as_of
    days = sorted(stores.prices.trade_dates(first, last))
    lists = [(c.as_of, card_holdings(c)) for c in answered]
    symbols = {s for _, held in lists for s in held}
    opens, closes = _panels(stores, symbols, first, last)
    plain, vetoed = veto_scorecards(
        lists, saved, opens, closes, days, round_trip_cost=round_trip_rate(costs)
    )
    first_fill = plain.periods[0].fill_day if plain.periods else None
    bars = stores.indices.get_bars(benchmark, first_fill or first, last)
    index = pd.Series([b.close for b in bars], index=[b.trade_date for b in bars], dtype=float)
    bench = index / index.iloc[0] if not index.empty else index
    return VetoScorecard(plain, vetoed, veto_effect(plain.periods, saved), first_fill, bench)


def _panels(
    stores: PickStores, symbols: set[str], start: date, end: date
) -> tuple[pd.DataFrame, pd.DataFrame]:
    opens, closes = {}, {}
    for s in sorted(symbols):
        candles = stores.prices.get_candles(s, start, end, adjusted=True)
        opens[s] = pd.Series({c.trade_date: c.open for c in candles}, dtype=float)
        closes[s] = pd.Series({c.trade_date: c.close for c in candles}, dtype=float)
    return pd.DataFrame(opens).sort_index(), pd.DataFrame(closes).sort_index()
