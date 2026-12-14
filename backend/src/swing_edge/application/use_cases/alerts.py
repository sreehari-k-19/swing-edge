"""Use cases: evening alerts digest and morning order reminder (Phase 1.5, v2 momentum).

Reads end-of-day data only. The rules live in `domain/alerts/rules.py`.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from swing_edge.application.ports.market_data import LivePriceSource
from swing_edge.application.ports.repositories import (
    AlertLog,
    BanRepository,
    EventRepository,
    IndexRepository,
    PaperRepository,
    PriceRepository,
    SurveillanceRepository,
    UniverseRepository,
)
from swing_edge.application.use_cases.paper import adjusted_closes
from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.alerts.rules import (
    Alert,
    Urgency,
    buffer_watch,
    digest,
    drawdown_alert,
    events_ahead,
    gap_warnings,
    holding_crashes,
    order_reminder,
    regime_change,
    suppress,
)
from swing_edge.domain.portfolio.momentum import MomentumParams, momentum_scores
from swing_edge.domain.risk.money import to_decimal

FRIDAY = 4
LOOKBACK = timedelta(days=20)

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class AlertStores:
    prices: PriceRepository
    indices: IndexRepository
    universe: UniverseRepository
    events: EventRepository
    bans: BanRepository
    surveillance: SurveillanceRepository
    paper: PaperRepository
    log: AlertLog


@dataclass(frozen=True, slots=True)
class EveningAlerts:
    sent: tuple[Alert, ...]
    digest: str
    urgent: tuple[str, ...] = field(default=())


def evening_alerts(day: date, stores: AlertStores, params: MomentumParams) -> EveningAlerts:
    """Run every rule for `day`, drop repeats, record what is sent."""
    holdings = set(stores.paper.positions()) if stores.paper.account() else set()
    found: list[Alert] = []
    found += _gaps(day, stores)
    found += _regime(day, stores)
    found += _crashes(day, holdings, stores)
    if day.weekday() == FRIDAY and holdings:
        found += buffer_watch(day, holdings, _ranks(day, stores, params), params.buffer_rank)
    found += events_ahead(
        day, holdings, stores.events.events_between(day, day + timedelta(days=14))
    )
    found += drawdown_alert(day, stores.paper.equity_curve())
    sent = suppress(found, stores.log.last_sent(day - timedelta(days=14)), day)
    stores.log.record(sent)
    urgent = tuple(a.text for a in sent if a.urgency is Urgency.URGENT)
    return EveningAlerts(tuple(sent), digest(day, sent), urgent)


def morning_reminder(day: date, paper: PaperRepository) -> str | None:
    """Text for today's orders if a card made before today is still pending."""
    card = paper.pending_card()
    if card is None or card.as_of >= day:
        return None
    return order_reminder(card)


@dataclass(frozen=True, slots=True)
class EntryCheck:
    alerts: tuple[Alert, ...]
    missing: tuple[str, ...]
    failed: bool
    text: str


def entry_check(day: date, paper: PaperRepository, live: LivePriceSource) -> EntryCheck | None:
    """9:20 AM: live prices of a pending card's buys vs the 5% gap rule. Warns only."""
    card = paper.pending_card()
    if card is None or card.as_of >= day or not card.buys:
        return None
    symbols = [line.symbol for line in card.buys]
    try:
        prices = live.last_prices(symbols)
    except DataSourceError as exc:
        log.warning("entry_check_failed", date=str(day), error=str(exc))
        text = (
            f"Entry check {day}: live prices unavailable ({exc}); check prices in the broker app."
        )
        return EntryCheck((), tuple(symbols), True, text)
    alerts = tuple(gap_warnings(day, card.buys, prices, live=True))
    missing = tuple(s for s in symbols if s not in prices)
    return EntryCheck(alerts, missing, False, _entry_text(day, alerts, missing))


def _entry_text(day: date, alerts: tuple[Alert, ...], missing: tuple[str, ...]) -> str:
    lines = [f"Entry check {day} (live prices; warning only, the card is unchanged):"]
    lines += [f"- {a.text}" for a in alerts] or [
        "- No buy gapped more than 5% above its card price."
    ]
    if missing:
        lines.append(f"- No live price for {', '.join(missing)}: check in the broker app.")
    return "\n".join(lines)


def _gaps(day: date, stores: AlertStores) -> list[Alert]:
    latest = stores.paper.latest_card()
    if latest is None or latest[1] != "filled":
        return []
    card = latest[0]
    if stores.prices.previous_trade_date(day) != card.as_of:
        return []  # only on the fill day (first trading day after the card)
    opens = {}
    for line in card.buys:
        candles = stores.prices.get_candles(line.symbol, day, day)
        if candles:
            opens[line.symbol] = to_decimal(candles[0].open)
    return gap_warnings(day, card.buys, opens)


def _regime(day: date, stores: AlertStores) -> list[Alert]:
    history = regime_history(stores.indices, day - LOOKBACK, day).by_day
    days = sorted(d for d in history if d <= day)
    if len(days) < 2 or days[-1] != day:  # noqa: PLR2004 - today and the day before
        return []
    before, now = history[days[-2]], history[days[-1]]
    return regime_change(day, before.value if before else None, now.value if now else None)


def _crashes(day: date, holdings: set[str], stores: AlertStores) -> list[Alert]:
    if not holdings:
        return []
    prev = stores.prices.previous_trade_date(day)
    if prev is None:
        return []
    flagged = dict.fromkeys(stores.bans.banned_on(day) & holdings, "F&O ban")
    for s in (stores.surveillance.symbols_on(day) or set()) & holdings:
        flagged.setdefault(s, "ASM/GSM surveillance")
    return holding_crashes(
        day,
        holdings,
        stores.prices.closes_on(prev, adjusted=True),
        stores.prices.closes_on(day, adjusted=True),
        flagged,
    )


def _ranks(day: date, stores: AlertStores, params: MomentumParams) -> dict[str, int]:
    return momentum_ranks(stores.prices, stores.universe, day, params)


def momentum_ranks(
    prices: PriceRepository, universe: UniverseRepository, day: date, params: MomentumParams
) -> dict[str, int]:
    """Momentum rank (1 = strongest) of each universe stock on `day`."""
    members = set(universe.members_on(day))
    closes = adjusted_closes(prices, members, day)
    scores = momentum_scores(closes, params)
    if scores.empty:
        return {}
    row = scores.iloc[-1].dropna().sort_values(ascending=False)
    return {str(s): i + 1 for i, s in enumerate(row.index)}
