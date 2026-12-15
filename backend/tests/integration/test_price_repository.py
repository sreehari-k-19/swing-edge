from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import inspect

from swing_edge.application.jobs import StepRecord
from swing_edge.application.ports.repositories import PaperPosition, PriceRepository
from swing_edge.domain.ai.news_check import NewsCheck, RedFlag, Verdict
from swing_edge.domain.ai.picks import AiPick, AiPickList, PickAdvice, SizeHint, TimingHint
from swing_edge.domain.ai.plan import AiPlan, Entry, PlanLine
from swing_edge.domain.alerts.rules import Alert, AlertKind, Urgency
from swing_edge.domain.journal.fills import Fill
from swing_edge.domain.market.adjustment import FactorSegment
from swing_edge.domain.market.events import CorporateEvent, EventKind
from swing_edge.domain.market.flows import Deal, DealKind, DealSide, FiiDiiFlow, FlowCategory
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot
from swing_edge.domain.market.models import Candle, DeliveryRecord, IndexBar, Symbol
from swing_edge.domain.market.news import NewsItem, Sentiment, SentimentLabel
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.domain.signals.quality import BanEntry, SurveillanceEntry
from swing_edge.infrastructure.persistence import migrations
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlAlertLog,
    SqlBanRepository,
    SqlDeliveryRepository,
    SqlEventRepository,
    SqlFlowRepository,
    SqlFundamentalsRepository,
    SqlIndexRepository,
    SqlJobLog,
    SqlJournalRepository,
    SqlNewsCheckRepository,
    SqlNewsRepository,
    SqlPaperRepository,
    SqlPickListRepository,
    SqlPlanRepository,
    SqlPriceRepository,
    SqlSurveillanceRepository,
    SqlSymbolRepository,
    SqlUniverseRepository,
)

pytestmark = pytest.mark.integration

D0 = date(2026, 12, 1)
EXPECTED_TABLES = {
    "symbols",
    "prices_daily",
    "corp_actions",
    "index_daily",
    "fii_dii",
    "delivery",
    "events",
    "fundamentals",
    "news",
    "signals",
    "trade_cards",
    "trades",
    "job_runs",
    "universe_daily",
    "fno_ban",
    "surveillance",
    "deals",
    "paper_account",
    "paper_positions",
    "rebalance_cards",
    "paper_equity",
    "fills",
    "alerts_sent",
    "news_checks",
    "ai_pick_lists",
    "ai_plans",
}


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    url = f"sqlite:///{tmp_path / 'nested' / 'test.db'}"
    migrations.upgrade(url)
    return url


@pytest.fixture
def repo(db_url: str) -> PriceRepository:
    return SqlPriceRepository(make_session_factory(make_engine(db_url)))


def candle(symbol: str, day: date, close: float = 100.0) -> Candle:
    return Candle(symbol, day, 100.0, max(close, 100.0) + 1, min(close, 100.0) - 1, close, 1000)


def test_migration_creates_all_tables(db_url: str) -> None:
    tables = set(inspect(make_engine(db_url)).get_table_names())
    assert tables >= EXPECTED_TABLES


def test_write_and_read_candle(repo: PriceRepository) -> None:
    assert repo.upsert_candles([candle("ABC", D0)]) == 1
    assert repo.get_candles("ABC", D0, D0) == [candle("ABC", D0)]


def test_upsert_replaces_same_day(repo: PriceRepository) -> None:
    repo.upsert_candles([candle("ABC", D0, close=100.0)])
    repo.upsert_candles([candle("ABC", D0, close=110.0)])
    [stored] = repo.get_candles("ABC", D0, D0)
    assert stored.close == 110.0


def test_range_filter_and_order(repo: PriceRepository) -> None:
    days = [D0 + timedelta(days=i) for i in range(5)]
    repo.upsert_candles([candle("ABC", d) for d in reversed(days)] + [candle("XYZ", D0)])
    got = repo.get_candles("ABC", days[1], days[3])
    assert [c.trade_date for c in got] == days[1:4]


def test_latest_trade_date(repo: PriceRepository) -> None:
    assert repo.latest_trade_date() is None
    repo.upsert_candles([candle("ABC", D0), candle("XYZ", D0 + timedelta(days=2))])
    assert repo.latest_trade_date() == D0 + timedelta(days=2)


def test_large_batch_crosses_chunk_size(repo: PriceRepository) -> None:
    rows = [candle(f"S{i}", D0) for i in range(2500)]
    assert repo.upsert_candles(rows) == 2500
    assert repo.upsert_candles([]) == 0


def test_trade_dates_in_range(repo: PriceRepository) -> None:
    days = [D0 + timedelta(days=i) for i in range(4)]
    repo.upsert_candles([candle("ABC", d) for d in days] + [candle("XYZ", days[1])])
    assert repo.trade_dates(days[1], days[2]) == {days[1], days[2]}


def test_adjustment_segments_applied_and_reset(repo: PriceRepository) -> None:
    days = [D0 + timedelta(days=i) for i in range(4)]
    repo.upsert_candles([candle("ABC", d, close=100.0) for d in days])
    ex = days[2]
    repo.apply_adjustment(
        "ABC", [FactorSegment(days[1], ex, 0.5), FactorSegment(None, days[1], 0.25)]
    )
    adjusted = repo.get_candles("ABC", days[0], days[3], adjusted=True)
    assert [c.close for c in adjusted] == [25.0, 50.0, 100.0, 100.0]
    assert [c.volume for c in adjusted] == [4000, 2000, 1000, 1000]
    assert repo.get_candles("ABC", days[0], days[0])[0].close == 100.0  # raw kept
    repo.apply_adjustment("ABC", [])
    assert [c.close for c in repo.get_candles("ABC", days[0], days[3], adjusted=True)] == [
        100.0
    ] * 4


def test_symbols_and_liquid_symbols(repo: PriceRepository) -> None:
    def c(symbol: str, day: date, turnover: float) -> Candle:
        return Candle(symbol, day, 10.0, 10.0, 10.0, 10.0, 1, turnover)

    repo.upsert_candles(
        [
            c("LIQ", D0, 30e7),
            c("LIQ", D0 + timedelta(1), 10e7),
            c("THIN", D0, 1e7),
            c("THIN", D0 + timedelta(1), 39e7),
            c("DRY", D0, 1e7),
        ]
    )
    assert repo.symbols() == ["DRY", "LIQ", "THIN"]
    assert repo.liquid_symbols(20e7, window_days=2) == ["LIQ", "THIN"]  # THIN: (1+39)/2 = 20
    assert repo.liquid_symbols(25e7, window_days=2) == ["LIQ"]


def test_index_and_delivery_repositories(db_url: str) -> None:
    sessions = make_session_factory(make_engine(db_url))
    indices, delivery = SqlIndexRepository(sessions), SqlDeliveryRepository(sessions)
    bar = IndexBar("NIFTY 50", D0, 100.0, 110.0, 90.0, 105.0)
    assert indices.upsert_bars([bar, IndexBar("INDIA VIX", D0, 15.0, 15.0, 13.0, 14.0)]) == 2
    assert indices.upsert_bars([IndexBar("NIFTY 50", D0, 100.0, 120.0, 90.0, 115.0)]) == 1
    [stored] = indices.get_bars("NIFTY 50", D0, D0)
    assert stored.close == 115.0
    assert indices.trade_dates(D0, D0) == {D0}

    rec = DeliveryRecord("ABC", D0, 1000, 600, 60.0)
    assert delivery.upsert_delivery([rec]) == 1
    assert delivery.get_delivery("ABC", D0, D0) == [rec]
    assert delivery.trade_dates(D0, D0 + timedelta(1)) == {D0}


def test_load_frame_and_universe_repository(db_url: str) -> None:
    sessions = make_session_factory(make_engine(db_url))
    prices, universe = SqlPriceRepository(sessions), SqlUniverseRepository(sessions)
    prices.upsert_candles([candle("ABC", D0), candle("XYZ", D0 + timedelta(1))])
    frame = prices.load_frame(D0, D0)
    assert list(frame.columns) == ["symbol", "trade_date", "close", "turnover"]
    assert frame["symbol"].tolist() == ["ABC"]

    members = pd.DataFrame(
        {
            "trade_date": [D0, D0, D0 + timedelta(1)],
            "symbol": ["ABC", "XYZ", "ABC"],
            "avg_turnover": [3e8, 2e8, 3e8],
            "close": [100.0, 60.0, 101.0],
        }
    )
    assert universe.replace_range(D0, D0 + timedelta(1), members) == 3
    assert universe.members_on(D0) == ["ABC", "XYZ"]
    assert universe.daily_counts(D0, D0 + timedelta(1)) == {D0: 2, D0 + timedelta(1): 1}
    universe.replace_range(D0, D0, members.iloc[:1])
    assert universe.members_on(D0) == ["ABC"]
    assert universe.members_on(D0 + timedelta(1)) == ["ABC"]  # outside replaced range


def test_closes_previous_date_and_index_names(db_url: str) -> None:
    sessions = make_session_factory(make_engine(db_url))
    prices, indices = SqlPriceRepository(sessions), SqlIndexRepository(sessions)
    d1, d2 = D0, D0 + timedelta(3)
    prices.upsert_candles([candle("ABC", d1, close=100.0), candle("ABC", d2, close=50.0)])
    prices.apply_adjustment("ABC", [FactorSegment(None, d2, 0.5)])
    assert prices.closes_on(d1) == {"ABC": 100.0}
    assert prices.closes_on(d1, adjusted=True) == {"ABC": 50.0}
    assert prices.previous_trade_date(d2) == d1
    assert prices.previous_trade_date(d1) is None
    indices.upsert_bars([IndexBar("NIFTY 50", d1, 1.0, 1.0, 1.0, 1.0)])
    assert indices.names_on(d1) == {"NIFTY 50"}
    assert indices.names_on(d2) == set()


def test_event_repository_replace_year(db_url: str) -> None:
    repo = SqlEventRepository(make_session_factory(make_engine(db_url)))
    e1 = CorporateEvent(
        "ABC", date(2024, 7, 19), EventKind.RESULTS, date(2024, 7, 11), "Financial Results"
    )
    e2 = CorporateEvent("ABC", date(2024, 7, 19), EventKind.EX_DATE, date(2024, 7, 12))
    e3 = CorporateEvent("XYZ", date(2025, 1, 5), EventKind.BOARD_MEETING, date(2025, 1, 1))
    assert repo.replace_year(2024, [e1, e2]) == 2
    repo.replace_year(2025, [e3])
    assert repo.events_between(date(2024, 1, 1), date(2025, 12, 31)) == [e2, e1, e3]
    repo.replace_year(2024, [e1])
    assert repo.events_between(date(2024, 1, 1), date(2024, 12, 31)) == [e1]


def test_fundamentals_repository(db_url: str) -> None:
    repo = SqlFundamentalsRepository(make_session_factory(make_engine(db_url)))
    a = FundamentalsSnapshot("ABC", date(2026, 1, 5), "yfinance", roe_pct=10.0, sector="Energy")
    b = FundamentalsSnapshot("ABC", date(2026, 1, 12), "yfinance", roe_pct=11.0)
    assert repo.upsert_snapshots([a, b]) == 2
    assert (
        repo.upsert_snapshots(
            [FundamentalsSnapshot("ABC", date(2026, 1, 12), "yfinance", roe_pct=12.0)]
        )
        == 1
    )
    assert repo.latest_known("ABC", date(2026, 1, 11)) == a
    assert repo.latest_known("ABC", date(2026, 2, 1)).roe_pct == 12.0  # type: ignore[union-attr]
    assert repo.latest_known("ABC", date(2026, 1, 1)) is None
    assert repo.latest_as_of() == date(2026, 1, 12)


def test_sector_snapshots_newest_per_symbol(db_url: str) -> None:
    repo = SqlFundamentalsRepository(make_session_factory(make_engine(db_url)))
    old = FundamentalsSnapshot("AAA", date(2026, 1, 5), "y", roe_pct=1.0, sector="IT")
    new = FundamentalsSnapshot("AAA", date(2026, 2, 5), "y", roe_pct=2.0, sector="IT")
    other = FundamentalsSnapshot("BBB", date(2026, 1, 5), "y", roe_pct=3.0, sector="Energy")
    repo.upsert_snapshots([old, new, other])
    assert repo.sector_snapshots("IT", date(2026, 3, 1)) == [new]
    assert repo.sector_snapshots("IT", date(2026, 1, 20)) == [old]  # no look-ahead
    assert repo.sector_snapshots("Nope", date(2026, 3, 1)) == []


def test_ban_and_surveillance_repositories(db_url: str) -> None:
    sessions = make_session_factory(make_engine(db_url))
    bans, surv = SqlBanRepository(sessions), SqlSurveillanceRepository(sessions)
    assert bans.upsert_bans([BanEntry(D0, "ABC"), BanEntry(D0, "XYZ")]) == 2
    bans.upsert_bans([BanEntry(D0, "ABC")])  # duplicate ignored
    assert bans.banned_on(D0) == {"ABC", "XYZ"}
    assert bans.trade_dates(D0, D0) == {D0}

    assert surv.symbols_on(D0) is None  # no snapshot yet
    surv.replace_day(D0, [SurveillanceEntry(D0, "ABC", "GSM Stage I")])
    assert surv.symbols_on(D0 + timedelta(5)) == {"ABC"}  # latest snapshot carries forward
    assert surv.symbols_on(D0 - timedelta(1)) is None
    surv.replace_day(D0, [])
    assert surv.symbols_on(D0) == set()


def test_members_and_bans_between(db_url: str) -> None:
    sessions = make_session_factory(make_engine(db_url))
    universe, bans = SqlUniverseRepository(sessions), SqlBanRepository(sessions)
    members = pd.DataFrame(
        {
            "trade_date": [D0, D0],
            "symbol": ["ABC", "XYZ"],
            "avg_turnover": [3e8, 3e8],
            "close": [100.0, 100.0],
        }
    )
    universe.replace_range(D0, D0, members)
    assert universe.members_between(D0, D0) == {D0: frozenset({"ABC", "XYZ"})}
    bans.upsert_bans([BanEntry(D0, "ABC")])
    assert bans.bans_between(D0, D0 + timedelta(3)) == {D0: frozenset({"ABC"})}


def test_symbol_repository(db_url: str) -> None:
    repo = SqlSymbolRepository(make_session_factory(make_engine(db_url)))
    assert repo.upsert_symbols([Symbol("ABC", isin="INE1"), Symbol("GOLDBEES", isin="INF1")]) == 2
    repo.upsert_symbols([Symbol("ABC", isin="INE2")])
    assert repo.isins() == {"ABC": "INE2", "GOLDBEES": "INF1"}


def test_job_log(db_url: str) -> None:
    log = SqlJobLog(make_session_factory(make_engine(db_url)), "daily")
    at = datetime(2026, 12, 12, 13, tzinfo=UTC)
    log.record(StepRecord("load", "ok", "loaded 1", at, at))
    log.record(StepRecord("validate", "blocked", "stale", at, at))
    rows = log.recent(5)
    assert [(n, s) for n, s, _ in rows] == [("daily:validate", "blocked"), ("daily:load", "ok")]


def test_flow_repository(db_url: str) -> None:
    repo = SqlFlowRepository(make_session_factory(make_engine(db_url)))
    flow = FiiDiiFlow(D0, FlowCategory.FII, 100.0, 150.0, -50.0)
    assert repo.upsert_fii_dii([flow]) == 1
    assert repo.upsert_fii_dii([FiiDiiFlow(D0, FlowCategory.FII, 110.0, 150.0, -40.0)]) == 1
    deal = Deal(D0, "ABC", DealKind.BULK, "SOME FUND", DealSide.BUY, 1000, 50.0)
    assert repo.upsert_deals([deal, deal]) == 2  # same key twice -> one row, updated


def test_paper_repository(db_url: str) -> None:
    repo = SqlPaperRepository(make_session_factory(make_engine(db_url)))
    assert repo.account() is None and repo.latest_card() is None
    repo.open_account(D0, Decimal(100_000))
    repo.save_state(Decimal(50_000), [PaperPosition("ABC", 10, D0, Decimal("100.50"))])
    assert repo.account().cash == Decimal("50000.00")  # type: ignore[union-attr]
    assert repo.positions()["ABC"].quantity == 10
    card = RebalanceCard(
        D0, "bullish", (CardLine("XYZ", 5, Decimal("10.5")),), (), ("ABC",), ("note",)
    )
    repo.save_card(card)
    assert repo.pending_card() == card
    repo.mark_filled(D0, D0 + timedelta(1))
    assert repo.pending_card() is None and repo.latest_card() == (card, "filled")
    repo.open_account(D0, Decimal(1))  # reset clears positions
    assert repo.positions() == {}


def test_paper_equity_and_journal(db_url: str) -> None:
    sessions = make_session_factory(make_engine(db_url))
    paper, journal = SqlPaperRepository(sessions), SqlJournalRepository(sessions)
    paper.record_equity(D0, Decimal(100_000), Decimal(5_000))
    paper.record_equity(D0, Decimal(101_000), Decimal(5_000))  # same day replaces
    assert paper.equity_curve() == {D0: Decimal("101000.00")}
    paper.save_card(RebalanceCard(D0, None, (), (), ()))
    assert [c.as_of for c in paper.cards()] == [D0]
    fill = Fill(D0, "ABC", "buy", 10, Decimal("100.25"), D0, "chased entry")
    journal.add_fill(fill)
    assert journal.fills() == [fill]


def test_alert_log(db_url: str) -> None:
    log = SqlAlertLog(make_session_factory(make_engine(db_url)))
    first = Alert(AlertKind.DRAWDOWN, D0, None, Urgency.IMPORTANT, "10% down", level=1)
    later = Alert(AlertKind.DRAWDOWN, D0 + timedelta(days=1), None, Urgency.URGENT, "15%", level=2)
    crash = Alert(AlertKind.HOLDING_CRASH, D0, "ABC", Urgency.URGENT, "ABC fell 12%")
    log.record([first, crash])
    log.record([later])
    assert log.last_sent(D0) == {
        ("drawdown", None): (D0 + timedelta(days=1), 2),
        ("holding_crash", "ABC"): (D0, 1),
    }
    assert log.last_sent(D0 + timedelta(days=1)) == {("drawdown", None): (later.day, 2)}
    assert log.recent(D0)[0] == later
    assert set(log.recent(D0)) == {first, later, crash}


def test_news_repository(db_url: str) -> None:
    repo = SqlNewsRepository(make_session_factory(make_engine(db_url)))
    assert repo.latest_known() is None
    morning = NewsItem(
        "nse:1",
        "ABC",
        datetime(2026, 12, 1, 4, 0, tzinfo=UTC),
        "nse",
        "Press Release",
        "ABC Ltd: Press Release",
        "Order won.",
        "https://example.invalid/a.pdf",
    )
    evening = NewsItem(
        "nse:2",
        "XYZ",
        datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
        "nse",
        "Updates",
        "XYZ Ltd: Updates",
        "",
        None,
    )  # 17:30 IST: after the close
    assert repo.add([morning, evening]) == 2
    assert repo.add([morning]) == 0  # same uid: skipped
    assert repo.news_for(None, D0, D0) == [morning]
    assert repo.news_for({"XYZ"}, D0, D0 + timedelta(days=1)) == [evening]
    assert repo.latest_known() == D0 + timedelta(days=1)
    assert [i.uid for i in repo.unscored(10)] == ["nse:2", "nse:1"]  # newest first
    assert [i.uid for i in repo.unscored(10, {"ABC"})] == ["nse:1"]
    repo.set_sentiment({"nse:1": Sentiment(SentimentLabel.POSITIVE, 0.8)})
    assert [i.uid for i in repo.unscored(10)] == ["nse:2"]


def test_news_check_repository(db_url: str) -> None:
    repo = SqlNewsCheckRepository(make_session_factory(make_engine(db_url)))
    check = NewsCheck(
        "ABC",
        D0,
        Verdict.RISK_FLAG,
        (RedFlag.PLEDGE,),
        ("for",),
        ("against",),
        0.6,
        "Pledge rose.",
        "gemini:x",
        "h1",
    )
    assert repo.get("h1") is None
    repo.add(check)
    repo.add(check)  # same hash: ignored
    assert repo.get("h1") == check
    assert repo.for_day(D0) == [check] and repo.for_day(D0 + timedelta(days=1)) == []


def test_pick_list_repository(db_url: str) -> None:
    repo = SqlPickListRepository(make_session_factory(make_engine(db_url)))
    first = AiPickList(
        D0,
        "bullish",
        (AiPick("ABC", 0.7, ("trend",), ("vol",), ("results",), "ok"),),
        "ollama:x",
        "h1",
    )
    assert repo.get(D0) is None and repo.all() == []
    repo.save(first)
    assert repo.get(D0) == first
    advice = PickAdvice(TimingHint.WAIT, "results", SizeHint.SMALLER, "volatile", "50 DMA", "1m")
    advised = AiPickList(D0, None, (AiPick("ABC", 0.5, (), (), (), "x", advice),), "m", "h0")
    repo.save(advised)
    assert repo.get(D0) == advised
    rerun = AiPickList(D0, "bullish", (), "gemini:y", "h2")
    repo.save(rerun)  # same day: replaced
    later = AiPickList(D0 + timedelta(days=30), None, (), "m", "h3")
    repo.save(later)
    assert repo.all() == [rerun, later]


def test_plan_repository(db_url: str) -> None:
    repo = SqlPlanRepository(make_session_factory(make_engine(db_url)))
    plan = AiPlan(
        D0,
        "bullish",
        (
            PlanLine("ABC", Entry.NEXT_OPEN, 0.3, 0.15, 2, "trend"),
            PlanLine("XYZ", Entry.SKIP, 0.0, None, None, "results"),
        ),
        "ollama:x",
        "h1",
    )
    assert repo.get(D0) is None and repo.all() == []
    repo.save(plan)
    assert repo.get(D0) == plan
    repo.save(AiPlan(D0, None, (), "gemini:y", "h2"))  # same day: replaced
    assert repo.all()[0].model == "gemini:y" and len(repo.all()) == 1
