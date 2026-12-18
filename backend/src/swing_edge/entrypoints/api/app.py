"""FastAPI app (spec: backend API). Local only: run with `swing-edge api`.

Read-only except POST /run-check (ADR 0012), the v3 switch (0011) and "Ask AI now" (0014).

Routers only translate: they call use cases and repositories, never trading rules.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy.orm import Session, sessionmaker

from swing_edge.application.use_cases.ai_picks import PickStores, pick_scorecard
from swing_edge.application.use_cases.ai_plans import plan_scorecard
from swing_edge.application.use_cases.chance_paper import lane_summary
from swing_edge.application.use_cases.explain_card import ExplainStores, card_reasons
from swing_edge.application.use_cases.lane_compare import lane_compare
from swing_edge.application.use_cases.paper import paper_status
from swing_edge.application.use_cases.peer_compare import peer_views
from swing_edge.application.use_cases.portfolio_risk import portfolio_risk
from swing_edge.application.use_cases.regime_history import regime_history
from swing_edge.core.clock import IST
from swing_edge.core.config import Settings
from swing_edge.domain.ai.illustration import EXAMPLE_CAPITAL, example_pnl, example_position
from swing_edge.domain.ai.picks import PICK_EXIT, PickLeg
from swing_edge.domain.market.models import NIFTY_200
from swing_edge.domain.portfolio.momentum import DEFAULT_MOMENTUM
from swing_edge.domain.portfolio.paper_trades import Side, fill_gap
from swing_edge.domain.portfolio.rebalance import CardLine, open_may_have_passed
from swing_edge.domain.risk.costs import CostModel
from swing_edge.entrypoints.api.routers.ai_make import add_ai_make_routes, pick_list_out
from swing_edge.entrypoints.api.routers.ai_swing import (
    add_ai_swing_routes,
    plan_out,
    scorecard_out,
)
from swing_edge.entrypoints.api.routers.chance_paper import ChanceBookCache, add_chance_paper_routes
from swing_edge.entrypoints.api.routers.live import add_live_routes
from swing_edge.entrypoints.api.routers.run_check import add_run_check_routes
from swing_edge.entrypoints.api.routers.trade_book import add_trade_book_routes
from swing_edge.entrypoints.api.schemas import (
    AdviceGroupOut,
    AiCardOut,
    AiPickListOut,
    AiPlanOut,
    AlertOut,
    CardLineOut,
    CardOut,
    CorrelatedPairOut,
    EquityPoint,
    FillOut,
    Health,
    IndexPoint,
    JobStep,
    LaneCompareOut,
    LaneOut,
    NewsCheckOut,
    NewsStatusOut,
    PaperStatusOut,
    PeerMetricOut,
    PeersOut,
    PeerViewOut,
    PickPeriodOut,
    PickScorecardOut,
    PickStockOut,
    PlanScorecardOut,
    PortfolioRiskOut,
    PositionOut,
    ReasonOut,
    RegimeOut,
)
from swing_edge.entrypoints.live_watcher import LiveWatcher
from swing_edge.infrastructure.daily_runner import DailyRunner
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlAlertLog,
    SqlEventRepository,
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
    SqlSwingPlanRepository,
    SqlUniverseRepository,
    SqlVetoRepository,
)

ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]


def pick_stock_out(leg: PickLeg, count: int, fill_day: date) -> PickStockOut:
    """One AI-picks stock row: simulated prices, the fixed stop and target, and how it ended."""
    weight = 1 / count
    shares, amount = example_position(weight, leg.entry)
    stop_pct, reach = PICK_EXIT.stop_pct, PICK_EXIT.target_r * PICK_EXIT.stop_pct
    return PickStockOut(
        symbol=leg.symbol,
        buy_price=f"{leg.entry:.2f}",
        sell_price=f"{leg.exit_price:.2f}",
        ret=leg.exit_price / leg.entry - 1,
        weight=weight,
        example_shares=shares,
        example_amount=str(amount),
        example_pnl=str(example_pnl(weight, leg.entry, leg.exit_price)),
        exit_day=leg.exit_day,
        exit_reason=leg.reason,
        held=leg.held,
        stop_price=f"{leg.entry * (1 - stop_pct):.2f}",
        target_price=f"{leg.entry * (1 + reach):.2f}",
        hold_until=fill_day + timedelta(weeks=PICK_EXIT.hold_weeks),
    )


def create_app(settings: Settings) -> FastAPI:
    sessions = make_session_factory(make_engine(settings.database_url))
    watcher = LiveWatcher(settings, sessions)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        watcher.start()  # live paper watch (ADR 0015); does nothing without an Upstox token
        yield
        watcher.stop()

    app = FastAPI(title="Swing Edge", version="0.1.0", docs_url="/docs", lifespan=lifespan)
    # Blocks DNS-rebinding pages from reaching the local API (ADR 0012).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
    _routes(app, sessions)
    add_run_check_routes(app, DailyRunner(settings.data_dir))
    add_live_routes(app, sessions, watcher, settings)
    book_cache = ChanceBookCache(sessions)
    add_chance_paper_routes(app, sessions, book_cache)
    add_trade_book_routes(
        app,
        SqlPaperRepository(sessions),
        SqlJournalRepository(sessions),
        SqlPriceRepository(sessions),
        settings.real_budget,
    )
    _ai_routes(app, sessions)
    _pick_routes(app, sessions, book_cache, settings)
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

    @app.get("/paper/risk", response_model=PortfolioRiskOut)
    def paper_risk() -> PortfolioRiskOut:
        """Beta, volatility, VaR, CVaR and correlated pairs of the paper holdings (info only)."""
        risk = portfolio_risk(paper, prices, SqlIndexRepository(sessions), NIFTY_200)
        if risk is None:
            raise HTTPException(404, "no paper holdings or no price data")
        return PortfolioRiskOut(
            as_of=risk.as_of,
            holdings=risk.holdings,
            beta=risk.beta,
            volatility=risk.volatility,
            var_95=risk.var_95,
            cvar_95=risk.cvar_95,
            pairs=[
                CorrelatedPairOut(first=p.first, second=p.second, correlation=p.correlation)
                for p in risk.pairs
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
            late=open_may_have_passed(c.as_of, datetime.now(IST)),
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

    @app.get("/ai/peers", response_model=PeersOut)
    def ai_peers() -> PeersOut:
        """Each bought or kept stock against its sector's median (information only)."""
        latest = paper.latest_card()
        if latest is None:
            raise HTTPException(status_code=404, detail="no card yet")
        card = latest[0]
        symbols = {line.symbol for line in card.buys} | set(card.keeps)
        views = peer_views(symbols, SqlFundamentalsRepository(sessions), card.as_of)
        return PeersOut(
            as_of=card.as_of,
            stocks=[
                PeerViewOut(
                    symbol=v.symbol,
                    sector=v.sector,
                    contradiction=v.contradiction,
                    metrics=[
                        PeerMetricOut(
                            label=m.label,
                            value=m.value,
                            median=m.median,
                            peers=m.peers,
                            better=m.better,
                        )
                        for m in v.metrics
                    ],
                )
                for v in views
            ],
        )

    @app.get("/ai/news/status", response_model=NewsStatusOut)
    def news_status() -> NewsStatusOut:
        filings, scored = news.counts()
        return NewsStatusOut(filings=filings, scored=scored, latest=news.latest_known())


def _pick_routes(
    app: FastAPI,
    sessions: sessionmaker[Session],
    book_cache: ChanceBookCache,
    settings: Settings,
) -> None:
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
        return pick_list_out(lists[-1])

    plans = SqlPlanRepository(sessions)
    swing_plans = SqlSwingPlanRepository(sessions)
    add_ai_swing_routes(app, sessions, stores, swing_plans, settings)
    add_ai_make_routes(app, stores, plans, settings)

    @app.get("/ai/plan", response_model=AiPlanOut)
    def ai_plan() -> AiPlanOut:
        """The latest AI full plan (ADR 0009 C): untested; limits enforced by code."""
        saved = plans.all()
        if not saved:
            raise HTTPException(status_code=404, detail="no AI full plan yet")
        return plan_out(saved[-1])

    @app.get("/ai/plan/scorecard", response_model=PlanScorecardOut)
    def ai_plan_scorecard() -> PlanScorecardOut:
        """Paper scorecard of every AI full plan vs Nifty 200 (after costs)."""
        return scorecard_out(plan_scorecard(stores, plans, CostModel(), NIFTY_200))

    @app.get("/lanes/compare", response_model=LaneCompareOut)
    def lanes_compare() -> LaneCompareOut:
        """Paper lanes side by side: v2, AI picks, AI full plan (same maths, after costs)."""
        rows = lane_compare(
            stores,
            plans,
            SqlPaperRepository(sessions),
            SqlVetoRepository(sessions),
            costs=CostModel(),
            benchmark=NIFTY_200,
            swing=swing_plans,
        )
        rows = (*rows, lane_summary(book_cache.get()))
        return LaneCompareOut(
            lanes=[
                LaneOut(
                    name=r.name,
                    has_data=r.has_data,
                    total=r.total,
                    benchmark_total=r.benchmark_total,
                    max_drawdown=r.max_drawdown,
                    trades=r.trades,
                    win_rate=r.win_rate,
                    days=r.days,
                    too_early=r.too_early,
                )
                for r in rows
            ]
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
                    stocks=[pick_stock_out(leg, len(p.legs), p.fill_day) for leg in p.legs],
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
            example_capital=str(EXAMPLE_CAPITAL),
        )
