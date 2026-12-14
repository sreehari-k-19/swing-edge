"""FastAPI app (spec: backend API). Read-only, local only: run with `swing-edge api`.

Routers only translate: they call use cases and repositories, never trading rules.
"""

from datetime import date, timedelta
from decimal import Decimal

from fastapi import FastAPI, HTTPException
from sqlalchemy.orm import Session, sessionmaker

from swing_edge.application.use_cases.ai_picks import PickStores, pick_scorecard
from swing_edge.application.use_cases.ai_plans import plan_scorecard
from swing_edge.application.use_cases.explain_card import ExplainStores, card_reasons
from swing_edge.application.use_cases.paper import paper_status
from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.core.config import Settings
from swing_edge.domain.market.models import NIFTY_200
from swing_edge.domain.portfolio.momentum import DEFAULT_MOMENTUM
from swing_edge.domain.portfolio.paper_trades import Side, fill_gap
from swing_edge.domain.portfolio.rebalance import CardLine
from swing_edge.domain.risk.costs import CostModel
from swing_edge.entrypoints.api.routers.trade_book import add_trade_book_routes
from swing_edge.entrypoints.api.schemas import (
    AdviceGroupOut,
    AiCardOut,
    AiPickListOut,
    AiPickOut,
    AiPlanOut,
    AlertOut,
    CardLineOut,
    CardOut,
    EquityPoint,
    FillOut,
    Health,
    IndexPoint,
    JobStep,
    NewsCheckOut,
    NewsStatusOut,
    PaperStatusOut,
    PickAdviceOut,
    PickPeriodOut,
    PickScorecardOut,
    PlanLineOut,
    PlanScorecardOut,
    PlanTradeOut,
    PositionOut,
    ReasonOut,
    RegimeOut,
)
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlAlertLog,
    SqlEventRepository,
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
    SqlUniverseRepository,
)


def create_app(settings: Settings) -> FastAPI:
    sessions = make_session_factory(make_engine(settings.database_url))
    app = FastAPI(title="Swing Edge", version="0.1.0", docs_url="/docs")
    _routes(app, sessions)
    add_trade_book_routes(
        app,
        SqlPaperRepository(sessions),
        SqlJournalRepository(sessions),
        SqlPriceRepository(sessions),
        settings.real_budget,
    )
    _ai_routes(app, sessions)
    _pick_routes(app, sessions)
    return app


def _lines(lines: tuple[CardLine, ...], fills: dict[str, Decimal]) -> list[CardLineOut]:
    """Card lines with the paper fill price, once filled (`fills`: symbol -> price)."""
    out = []
    for c in lines:
        price = fills.get(c.symbol)
        out.append(
            CardLineOut(
                symbol=c.symbol,
                quantity=c.quantity,
                ref_price=str(c.ref_price),
                fill_price=None if price is None else str(price),
                slippage_pct=None if price is None else fill_gap(c.ref_price, price),
            )
        )
    return out


def _routes(app: FastAPI, sessions: sessionmaker[Session]) -> None:
    prices, paper = SqlPriceRepository(sessions), SqlPaperRepository(sessions)

    @app.get("/health", response_model=Health)
    def health() -> Health:
        jobs = [
            JobStep(name=n, status=s, started_at=t)
            for n, s, t in SqlJobLog(sessions, "daily").recent(20)
        ]
        return Health(latest_data=prices.latest_trade_date(), jobs=jobs)

    @app.get("/regime", response_model=RegimeOut)
    def regime() -> RegimeOut:
        day = prices.latest_trade_date()
        if day is None:
            return RegimeOut(day=None, regime=None)
        found = regime_history(SqlIndexRepository(sessions), day - timedelta(days=7), day).latest()
        value = found[1].value if found and found[1] else None
        return RegimeOut(day=found[0] if found else day, regime=value)

    @app.get("/paper/status", response_model=PaperStatusOut)
    def status() -> PaperStatusOut:
        st = paper_status(paper, prices)
        if st is None:
            raise HTTPException(404, "no paper account or no price data")
        return PaperStatusOut(
            as_of=st.as_of,
            capital=str(st.capital),
            cash=str(st.cash),
            equity=str(st.equity),
            return_pct=st.return_pct,
            positions=[
                PositionOut(symbol=s, quantity=q, last_close=str(p)) for s, q, p in st.positions
            ],
        )

    @app.get("/paper/card", response_model=CardOut)
    def card() -> CardOut:
        latest = paper.latest_card()
        if latest is None:
            raise HTTPException(404, "no rebalance card yet")
        c, state = latest
        filled = [f for f in paper.fills() if f.card_date == c.as_of]
        sold = {f.symbol: f.price for f in filled if f.side is Side.SELL}
        bought = {f.symbol: f.price for f in filled if f.side is Side.BUY}
        return CardOut(
            as_of=c.as_of,
            status=state,
            regime=c.regime,
            sells=_lines(c.sells, sold),
            buys=_lines(c.buys, bought),
            keeps=list(c.keeps),
            notes=list(c.notes),
        )

    @app.get("/paper/equity", response_model=list[EquityPoint])
    def equity() -> list[EquityPoint]:
        return [EquityPoint(day=d, equity=str(e)) for d, e in paper.equity_curve().items()]

    @app.get("/index/{name}", response_model=list[IndexPoint])
    def index(name: str, start: date, end: date | None = None) -> list[IndexPoint]:
        """Daily closes of an index, e.g. NIFTY 200 (benchmark for the equity chart)."""
        last = end or prices.latest_trade_date() or start
        bars = SqlIndexRepository(sessions).get_bars(name.upper(), start, last)
        return [IndexPoint(day=b.trade_date, close=b.close) for b in bars]

    @app.get("/journal/fills", response_model=list[FillOut])
    def fills() -> list[FillOut]:
        return [
            FillOut(
                fill_date=f.fill_date,
                symbol=f.symbol,
                side=f.side,
                quantity=f.quantity,
                price=str(f.price),
                card_date=f.card_date,
                note=f.note,
            )
            for f in SqlJournalRepository(sessions).fills()
        ]

    @app.get("/alerts", response_model=list[AlertOut])
    def alerts(days: int = 30) -> list[AlertOut]:
        """Alerts sent in the last `days` calendar days, newest first (Phase 1.5)."""
        last = prices.latest_trade_date()
        if last is None:
            return []
        return [
            AlertOut(
                day=a.day,
                kind=a.kind.value,
                symbol=a.symbol,
                urgency=a.urgency.name.lower(),
                text=a.text,
            )
            for a in SqlAlertLog(sessions).recent(last - timedelta(days=days))
        ]


def _ai_routes(app: FastAPI, sessions: sessionmaker[Session]) -> None:
    paper, news = SqlPaperRepository(sessions), SqlNewsRepository(sessions)
    stores = ExplainStores(
        SqlPriceRepository(sessions),
        SqlUniverseRepository(sessions),
        news,
        SqlEventRepository(sessions),
    )
    cache: dict[date, list[ReasonOut]] = {}  # reasons are fixed once a card exists

    @app.get("/ai/card", response_model=AiCardOut)
    def ai_card() -> AiCardOut:
        """Why the latest card holds what it holds, plus the AI news check (shadow mode)."""
        latest = paper.latest_card()
        if latest is None:
            raise HTTPException(status_code=404, detail="no card yet")
        card = latest[0]
        if card.as_of not in cache:
            reasons = card_reasons(card, stores, DEFAULT_MOMENTUM)
            actions = {line.symbol: "sell" for line in card.sells}
            actions |= {line.symbol: "buy" for line in card.buys}
            actions |= dict.fromkeys(card.keeps, "keep")
            cache[card.as_of] = [
                ReasonOut(symbol=s, action=actions[s], text=reasons[s]) for s in actions
            ]
        checks = [
            NewsCheckOut(
                symbol=c.symbol,
                verdict=c.verdict.value,
                red_flags=[f.value for f in c.red_flags],
                evidence_for=list(c.evidence_for),
                evidence_against=list(c.evidence_against),
                confidence=c.confidence,
                summary=c.summary,
                model=c.model,
            )
            for c in SqlNewsCheckRepository(sessions).for_day(card.as_of)
            if c.symbol in {line.symbol for line in card.buys}  # not ad-hoc `ai check` runs
        ]
        return AiCardOut(as_of=card.as_of, reasons=cache[card.as_of], checks=checks)

    @app.get("/ai/news/status", response_model=NewsStatusOut)
    def news_status() -> NewsStatusOut:
        filings, scored = news.counts()
        return NewsStatusOut(filings=filings, scored=scored, latest=news.latest_known())


def _pick_routes(app: FastAPI, sessions: sessionmaker[Session]) -> None:
    stores = PickStores(
        SqlPriceRepository(sessions),
        SqlUniverseRepository(sessions),
        SqlIndexRepository(sessions),
        SqlNewsRepository(sessions),
        SqlEventRepository(sessions),
        SqlPickListRepository(sessions),
        SqlSurveillanceRepository(sessions),
    )

    @app.get("/ai/picks", response_model=AiPickListOut)
    def ai_picks() -> AiPickListOut:
        """The latest AI pick list (ADR 0008): untested; you check every pick yourself."""
        lists = stores.lists.all()
        if not lists:
            raise HTTPException(status_code=404, detail="no AI pick list yet")
        latest = lists[-1]
        n = len(latest.picks)
        return AiPickListOut(
            as_of=latest.as_of,
            regime=latest.regime,
            model=latest.model,
            weight=1 / n if n else 0.0,
            picks=[
                AiPickOut(
                    symbol=p.symbol,
                    conviction=p.conviction,
                    reasons_for=list(p.reasons_for),
                    reasons_against=list(p.reasons_against),
                    risks=list(p.risks),
                    summary=p.summary,
                    advice=(
                        PickAdviceOut(
                            timing=p.advice.timing.value,
                            timing_why=p.advice.timing_why,
                            size=p.advice.size.value,
                            size_why=p.advice.size_why,
                            stop_idea=p.advice.stop_idea,
                            hold_idea=p.advice.hold_idea,
                        )
                        if p.advice is not None
                        else None
                    ),
                )
                for p in sorted(latest.picks, key=lambda p: -p.conviction)
            ],
        )

    plans = SqlPlanRepository(sessions)

    @app.get("/ai/plan", response_model=AiPlanOut)
    def ai_plan() -> AiPlanOut:
        """The latest AI full plan (ADR 0009 C): untested; limits enforced by code."""
        saved = plans.all()
        if not saved:
            raise HTTPException(status_code=404, detail="no AI full plan yet")
        plan = saved[-1]
        return AiPlanOut(
            as_of=plan.as_of,
            regime=plan.regime,
            model=plan.model,
            cash=plan.cash,
            lines=[
                PlanLineOut(
                    symbol=x.symbol,
                    entry=x.entry.value,
                    weight=x.weight,
                    stop_pct=x.stop_pct,
                    hold_months=x.hold_months,
                    why=x.why,
                )
                for x in plan.lines
            ],
        )

    @app.get("/ai/plan/scorecard", response_model=PlanScorecardOut)
    def ai_plan_scorecard() -> PlanScorecardOut:
        """Paper scorecard of every AI full plan vs Nifty 200 (after costs)."""
        card = plan_scorecard(stores, plans, CostModel(), NIFTY_200)
        return PlanScorecardOut(
            trades=[
                PlanTradeOut(
                    symbol=t.symbol,
                    weight=t.weight,
                    entry_day=t.entry_day,
                    exit_day=t.exit_day,
                    reason=t.reason.value,
                    ret=t.ret,
                )
                for t in card.trades
            ],
            total=card.total,
            benchmark_total=card.benchmark_total,
            stopped=card.stopped,
        )

    @app.get("/ai/picks/scorecard", response_model=PickScorecardOut)
    def ai_picks_scorecard() -> PickScorecardOut:
        """Paper scorecard of every AI pick list vs Nifty 200 (after costs)."""
        card = pick_scorecard(stores, CostModel(), NIFTY_200)
        return PickScorecardOut(
            periods=[
                PickPeriodOut(
                    as_of=p.as_of,
                    fill_day=p.fill_day,
                    exit_day=p.exit_day,
                    symbols=list(p.symbols),
                    ret=p.ret,
                    is_open=p.is_open,
                )
                for p in card.periods
            ],
            ai_total=float(card.equity.iloc[-1] - 1) if not card.equity.empty else None,
            benchmark_total=(
                float(card.benchmark.iloc[-1] - 1) if not card.benchmark.empty else None
            ),
            advice=[
                AdviceGroupOut(
                    label=g.label,
                    count=g.count,
                    mean_return=g.mean_return,
                    worst_return=g.worst_return,
                )
                for g in card.advice
            ],
        )
