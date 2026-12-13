from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from swing_edge.application.ports.repositories import PaperPosition
from swing_edge.core.config import Settings
from swing_edge.domain.ai.news_check import NewsCheck, RedFlag, Verdict
from swing_edge.domain.ai.picks import AiPick, AiPickList
from swing_edge.domain.ai.plan import AiPlan, Entry, PlanLine
from swing_edge.domain.alerts.rules import Alert, AlertKind, Urgency
from swing_edge.domain.journal.fills import Fill
from swing_edge.domain.market.models import INDIA_VIX, NIFTY_50, Candle, IndexBar
from swing_edge.domain.portfolio.rebalance import CardLine, RebalanceCard
from swing_edge.entrypoints.api.app import create_app
from swing_edge.infrastructure.persistence import migrations
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlAlertLog,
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
    }
    assert client.get("/ai/picks/scorecard").json() == {
        "periods": [],
        "ai_total": None,
        "benchmark_total": None,
        "advice": [],
    }
    assert client.get("/ai/news/status").json() == {"filings": 0, "scored": 0, "latest": None}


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
            DAYS[-30],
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
    picks = client.get("/ai/picks").json()
    assert picks["as_of"] == str(DAYS[-30]) and picks["weight"] == 0.5
    assert [p["symbol"] for p in picks["picks"]] == ["XYZ", "ABC"]  # highest conviction first
    card = client.get("/ai/picks/scorecard").json()
    assert len(card["periods"]) == 1 and card["periods"][0]["is_open"]
    assert card["periods"][0]["symbols"] == ["ABC", "XYZ"]
    assert card["ai_total"] is not None
    plan = client.get("/ai/plan").json()
    assert plan["cash"] == 0.7 and [x["entry"] for x in plan["lines"]] == ["next_open", "skip"]
    score = client.get("/ai/plan/scorecard").json()
    assert [t["symbol"] for t in score["trades"]] == ["ABC"]
    assert score["trades"][0]["reason"] == "open" and score["stopped"] == 0
