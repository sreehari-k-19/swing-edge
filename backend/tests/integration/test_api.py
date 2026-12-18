from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from swing_edge.application.ports.repositories import PaperPosition
from swing_edge.core.config import Settings
from swing_edge.domain.ai.news_check import NewsCheck, RedFlag, Verdict
from swing_edge.domain.ai.picks import AiPick, AiPickList
from swing_edge.domain.ai.plan import AiPlan, Entry, PlanLine
from swing_edge.domain.alerts.rules import Alert, AlertKind, Urgency
from swing_edge.domain.journal.fills import Fill
from swing_edge.domain.market.fundamentals import FundamentalsSnapshot
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, Candle, IndexBar
from swing_edge.domain.portfolio.paper_trades import PaperFill, Side
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.entrypoints.api.app import create_app
from swing_edge.infrastructure.persistence import migrations
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlAlertLog,
    SqlChancePaperRepository,
    SqlFundamentalsRepository,
    SqlIndexRepository,
    SqlJournalRepository,
    SqlNewsCheckRepository,
    SqlPaperRepository,
    SqlPickListRepository,
    SqlPlanRepository,
    SqlPriceRepository,
)

pytestmark = pytest.mark.integration
D0 = date(2026, 6, 1)
DAYS = [D0 + timedelta(days=i) for i in range(260)]


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    url = f"sqlite:///{tmp_path / 'api.db'}"
    migrations.upgrade(url)
    return TestClient(create_app(Settings(_env_file=None, db_url=url)))  # type: ignore[call-arg]


def test_empty_database(client: TestClient) -> None:
    health = client.get("/health").json()
    assert health == {"latest_data": None, "jobs": []}
    assert client.get("/regime").json() == {"day": None, "regime": None}
    assert client.get("/paper/status").status_code == 404
    assert client.get("/paper/card").status_code == 404
    assert client.get("/paper/book").status_code == 404
    assert client.get("/real/book").status_code == 404  # no price data yet
    assert client.get("/paper/equity").json() == []
    assert client.get("/journal/fills").json() == []
    assert client.get("/alerts").json() == []
    assert client.get("/ai/card").status_code == 404
    assert client.get("/ai/picks").status_code == 404
    assert client.get("/ai/plan").status_code == 404
    assert client.get("/ai/plan/scorecard").json() == {
        "trades": [],
        "total": None,
        "benchmark_total": None,
        "stopped": 0,
        "target_hits": 0,
        "example_capital": "100000",
    }
    assert client.get("/ai/picks/scorecard").json() == {
        "periods": [],
        "ai_total": None,
        "benchmark_total": None,
        "advice": [],
        "example_capital": "100000",
    }
    assert client.get("/paper/risk").status_code == 404
    assert client.get("/v3/book").status_code == 404
    assert client.get("/ai/peers").status_code == 404
    lanes = client.get("/lanes/compare").json()["lanes"]
    assert [x["name"] for x in lanes] == [
        "Momentum v2 (paper)",
        "AI pick list",
        "AI full plan",
        "v2 minus AI vetoes",
        "AI swing (any day)",
        "v3 chance (paper)",
    ]
    assert all(not x["has_data"] and x["too_early"] and x["total"] is None for x in lanes)
    assert client.get("/ai/news/status").json() == {"filings": 0, "scored": 0, "latest": None}


def _seed_sector(sessions: sessionmaker[Session]) -> None:
    """ABC lags three sector peers on ROE."""
    SqlFundamentalsRepository(sessions).upsert_snapshots(
        [
            FundamentalsSnapshot(sym, D0, "t", roe_pct=roe, sector="IT")
            for sym, roe in (("ABC", 5.0), ("P1", 10.0), ("P2", 20.0), ("P3", 30.0))
        ]
    )


def _check_peers_and_risk(client: TestClient) -> None:
    peers = client.get("/ai/peers").json()
    assert [x["symbol"] for x in peers["stocks"]] == ["ABC"]  # XYZ has no fundamentals
    assert peers["stocks"][0]["metrics"][0] == {
        "label": "ROE",
        "value": 5.0,
        "median": 20.0,
        "peers": 3,
        "better": False,
    }
    assert "ROE" in peers["stocks"][0]["contradiction"]
    risk = client.get("/paper/risk").json()
    assert risk["holdings"] == 1 and risk["pairs"] == []


def _check_pick_exit_rule(periods: list[dict[str, Any]]) -> None:
    """AI picks: a fixed stop 15% below, target +30%, 3 weeks (ADR 0016 amendment)."""
    assert len(periods) == 1 and not periods[0]["is_open"]  # the 3 week hold is over
    assert periods[0]["symbols"] == ["ABC", "XYZ"]
    for stock in periods[0]["stocks"]:
        assert stock["exit_reason"] in {"stop", "target", "hold"} and not stock["held"]
        buy = float(stock["buy_price"])
        assert float(stock["stop_price"]) == pytest.approx(buy * 0.85, abs=0.01)
        assert float(stock["target_price"]) == pytest.approx(buy * 1.30, abs=0.01)


def _check_open_plan_trade(score: dict[str, Any]) -> None:
    trade = score["trades"][0]
    assert trade["reason"] == "open" and score["stopped"] == 0 and score["target_hits"] == 0
    assert trade["hold_weeks"] == 2 and trade["hold_until"] == str(DAYS[-9] + timedelta(days=14))
    assert float(trade["target_price"]) == pytest.approx(float(trade["entry_price"]) * 1.3)  # 2R


def test_with_data(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'full.db'}"
    migrations.upgrade(url)
    sessions = make_session_factory(make_engine(url))
    SqlPriceRepository(sessions).upsert_candles(
        [Candle("ABC", d, 100, 101, 99, 100, 1000) for d in DAYS]
    )
    SqlIndexRepository(sessions).upsert_bars(
        [
            IndexBar(NIFTY_50, d, 10_000 + i, 10_000 + i, 10_000 + i, 10_000 + i)
            for i, d in enumerate(DAYS)
        ]
        + [IndexBar(INDIA_VIX, d, 14, 14, 14, 14) for d in DAYS]
    )
    _seed_sector(sessions)
    paper = SqlPaperRepository(sessions)
    paper.open_account(D0, Decimal(100_000))
    paper.save_state(Decimal(90_000), [PaperPosition("ABC", 100, D0, Decimal(100))])
    paper.save_card(
        RebalanceCard(DAYS[-1], "bullish", (), (CardLine("XYZ", 5, Decimal("10.5")),), ("ABC",))
    )
    paper.record_equity(D0, Decimal(100_000), Decimal(90_000))
    SqlJournalRepository(sessions).add_fill(Fill(D0, "ABC", "buy", 100, Decimal("100.1"), D0, "ok"))
    SqlNewsCheckRepository(sessions).add(
        NewsCheck(
            "XYZ",
            DAYS[-1],
            Verdict.RISK_FLAG,
            (RedFlag.PLEDGE,),
            (),
            ("pledge up",),
            0.6,
            "Promoter pledge rose.",
            "ollama:qwen3:8b",
            "h1",
        )
    )
    SqlPickListRepository(sessions).save(
        AiPickList(
            DAYS[-30],
            "bullish",
            (
                AiPick("ABC", 0.5, ("trend",), (), (), "steady"),
                AiPick("XYZ", 0.9, (), (), ("new",), "x"),
            ),
            "ollama:qwen3:8b",
            "h1",
        )
    )
    SqlPlanRepository(sessions).save(
        AiPlan(
            DAYS[-10],  # 10 days ago: the 2-week hold is not over yet
            "bullish",
            (
                PlanLine("ABC", Entry.NEXT_OPEN, 0.3, 0.15, 2, "trend"),
                PlanLine("XYZ", Entry.SKIP, 0.0, None, None, "results soon"),
            ),
            "ollama:qwen3:8b",
            "p1",
        )
    )
    SqlAlertLog(sessions).record(
        [
            Alert(AlertKind.HOLDING_CRASH, DAYS[-1], "ABC", Urgency.URGENT, "ABC fell 12%."),
            Alert(AlertKind.REGIME_CHANGE, DAYS[-90], None, Urgency.INFO, "old"),
        ]
    )

    client = TestClient(create_app(Settings(_env_file=None, db_url=url)))  # type: ignore[call-arg]
    assert client.get("/health").json()["latest_data"] == str(DAYS[-1])
    assert client.get("/regime").json() == {"day": str(DAYS[-1]), "regime": "bullish"}
    status = client.get("/paper/status").json()
    assert status["equity"] == "100000.00" and status["positions"][0]["symbol"] == "ABC"
    card = client.get("/paper/card").json()
    assert card["status"] == "pending" and card["buys"][0] == {
        "symbol": "XYZ",
        "quantity": 5,
        "ref_price": "10.5",
        "fill_price": None,  # pending: not filled yet
        "slippage_pct": None,
    }
    assert client.get("/paper/equity").json() == [{"day": str(D0), "equity": "100000.00"}]
    assert client.get("/journal/fills").json()[0]["price"] == "100.10"
    assert client.get("/docs").status_code == 200
    nifty = client.get("/index/nifty 50", params={"start": str(DAYS[-2])}).json()
    assert [p["day"] for p in nifty] == [str(DAYS[-2]), str(DAYS[-1])]
    alerts = client.get("/alerts").json()
    assert alerts == [
        {
            "day": str(DAYS[-1]),
            "kind": "holding_crash",
            "symbol": "ABC",
            "urgency": "urgent",
            "text": "ABC fell 12%.",
        }
    ]  # the 90-day-old alert is outside the default 30 days
    assert len(client.get("/alerts", params={"days": 120}).json()) == 2
    ai = client.get("/ai/card").json()
    assert ai["as_of"] == str(DAYS[-1])
    assert {(r["symbol"], r["action"]) for r in ai["reasons"]} == {("XYZ", "buy"), ("ABC", "keep")}
    keep = next(r for r in ai["reasons"] if r["symbol"] == "ABC")
    assert keep["text"].startswith("Keep: momentum rank")
    assert ai["checks"] == [
        {
            "symbol": "XYZ",
            "verdict": "risk_flag",
            "red_flags": ["pledge"],
            "evidence_for": [],
            "evidence_against": ["pledge up"],
            "confidence": 0.6,
            "summary": "Promoter pledge rose.",
            "model": "ollama:qwen3:8b",
        }
    ]
    _check_peers_and_risk(client)
    picks = client.get("/ai/picks").json()
    assert picks["as_of"] == str(DAYS[-30]) and picks["weight"] == 0.5
    assert [p["symbol"] for p in picks["picks"]] == ["XYZ", "ABC"]  # highest conviction first
    card = client.get("/ai/picks/scorecard").json()
    _check_pick_exit_rule(card["periods"])
    assert card["ai_total"] is not None
    plan = client.get("/ai/plan").json()
    assert plan["cash"] == 0.7 and [x["entry"] for x in plan["lines"]] == ["next_open", "skip"]
    score = client.get("/ai/plan/scorecard").json()
    assert [t["symbol"] for t in score["trades"]] == ["ABC"]
    _check_open_plan_trade(score)


def test_paper_book_and_card_fill_prices(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'book.db'}"
    migrations.upgrade(url)
    sessions = make_session_factory(make_engine(url))
    SqlPriceRepository(sessions).upsert_candles(
        [Candle(s, d, 110, 111, 109, 110, 1000) for d in DAYS[:40] for s in ("ABC", "XYZ")]
    )
    paper = SqlPaperRepository(sessions)
    paper.open_account(D0, Decimal(100_000))
    card = RebalanceCard(DAYS[9], "bullish", (CardLine("ABC", 100, Decimal(100)),), (), ())
    paper.save_card(card)
    buys = [
        PaperFill(D0, D0, "ABC", Side.BUY, 100, Decimal(100), Decimal(20)),
        PaperFill(D0, D0, "XYZ", Side.BUY, 50, Decimal(100), Decimal(10)),
    ]
    paper.save_state(Decimal(84_970), [], buys)
    sale = PaperFill(DAYS[10], DAYS[9], "ABC", Side.SELL, 100, Decimal(101), Decimal(25))
    paper.save_state(Decimal(95_045), [PaperPosition("XYZ", 50, D0, Decimal(100))], [sale])
    paper.mark_filled(DAYS[9], DAYS[10])
    client = TestClient(create_app(Settings(_env_file=None, db_url=url)))  # type: ignore[call-arg]

    book = client.get("/paper/book").json()
    assert book["as_of"] == str(DAYS[39]) and book["cash"] == "95045.00"
    assert book["kind"] == "paper" and book["budget"] == "100000.00" and not book["costs_estimated"]
    assert book["invested"] == "5500.0" and book["used_pct"] == pytest.approx(0.055)
    [holding] = book["holdings"]
    assert holding["symbol"] == "XYZ" and holding["buy_price"] == "100.00"
    assert holding["last_price"] == "110.0" and holding["pnl"] == "490.00"  # 500 gain - 10 costs
    [trade] = book["closed"]
    assert (trade["buy_date"], trade["sell_date"], trade["days_held"]) == (
        str(D0),
        str(DAYS[10]),
        10,
    )
    assert trade["pnl"] == "55.00" and trade["won"] is True  # 100 gain - 45 costs
    assert book["summary"]["trades"] == 1 and book["summary"]["win_rate"] == 1.0
    assert [f["side"] for f in book["fills"]] == ["sell", "buy", "buy"]

    line = client.get("/paper/card").json()["sells"][0]
    assert line["fill_price"] == "101.00" and line["slippage_pct"] == pytest.approx(0.01)
    SqlJournalRepository(sessions).add_fill(Fill(D0, "XYZ", "buy", 10, Decimal(100)))
    real = client.get("/real/book").json()
    assert real["kind"] == "real" and real["costs_estimated"] and real["budget"] is None
    assert real["holdings"][0]["symbol"] == "XYZ" and real["used_pct"] is None
    SqlJournalRepository(sessions).add_fill(Fill(D0, "ABC", "sell", 1, Decimal(100)))
    assert client.get("/real/book").status_code == 409  # sold what was never logged
    paper.open_account(DAYS[20], Decimal(50_000))  # reset clears the history
    assert client.get("/paper/book").json()["fills"] == []


def test_v3_paper_book_and_the_guarded_switch(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'v3.db'}"
    migrations.upgrade(url)
    sessions = make_session_factory(make_engine(url))
    SqlPriceRepository(sessions).upsert_candles(
        [Candle("ABC", d, 100, 101, 99, 100, 1000) for d in DAYS]
    )
    SqlChancePaperRepository(sessions).open_account(DAYS[-10], Decimal(1_000_000))
    client = TestClient(create_app(Settings(_env_file=None, db_url=url)))  # type: ignore[call-arg]
    book = client.get("/v3/book").json()
    assert book["capital"] == "1000000.00" and book["enabled"] is True
    assert book["holdings"] == [] and book["pending"] == [] and book["trades"] == []
    assert client.post("/v3/switch", json={"enabled": False}).status_code == 403
    off = client.post("/v3/switch", json={"enabled": False}, headers={"X-Swing-Edge": "v3-switch"})
    assert off.status_code == 200
    assert client.get("/v3/book").json()["enabled"] is False
    lanes = client.get("/lanes/compare").json()["lanes"]
    assert lanes[-1]["name"] == "v3 chance (paper)" and lanes[-1]["has_data"] is True


def test_v3_switch_needs_an_account(client: TestClient) -> None:
    res = client.post("/v3/switch", json={"enabled": True}, headers={"X-Swing-Edge": "v3-switch"})
    assert res.status_code == 404


def test_ai_swing_routes_guard_and_empty_state(client: TestClient) -> None:
    assert client.get("/ai/swing").status_code == 404
    card = client.get("/ai/swing/scorecard").json()
    assert card["trades"] == [] and card["total"] is None
    assert client.post("/ai/swing/ask").status_code == 403  # header missing
    asked = client.post("/ai/swing/ask", headers={"X-Swing-Edge": "ai-swing"})
    assert asked.status_code in {409, 503}  # no price data, or no model: never a crash


def test_live_watch_is_off_without_a_token_and_the_book_is_empty(client: TestClient) -> None:
    status = client.get("/live/status").json()
    assert status["running"] is False and status["reason"] == "not started"  # no lifespan here
    assert status["watching"] == 0 and status["last_error"] is None
    book = client.get("/live/book").json()
    assert [x["name"] for x in book["lanes"]] == ["Live v2 card (paper)", "Live AI swing (paper)"]
    assert all(x["total"] == 0 and x["positions"] == [] and x["fills"] == 0 for x in book["lanes"])


def test_ai_make_routes_guard_and_never_crash(client: TestClient) -> None:
    for path in ("/ai/picks/make", "/ai/plan/make"):
        assert client.post(path).status_code == 403  # header missing
        asked = client.post(path, headers={"X-Swing-Edge": "ai-make"})
        assert asked.status_code in {409, 503}  # no price data, or no model


def test_live_prices_empty_without_token(client: TestClient) -> None:
    body = client.get("/live/prices", params={"symbols": "INFY,TCS"}).json()
    assert body["prices"] == {}
