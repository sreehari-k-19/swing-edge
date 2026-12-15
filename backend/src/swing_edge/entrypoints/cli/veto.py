"""`swing-edge ai veto`: AI veto of the latest v2 card (ADR 0013). Wiring and output only."""

from typing import Annotated

import typer

from swing_edge.application.use_cases.ai_picks import PickStores
from swing_edge.application.use_cases.ai_vetoes import VetoScorecard, make_vetoes, veto_scorecard
from swing_edge.core.config import Settings, get_settings
from swing_edge.domain.ai.veto import VetoList
from swing_edge.domain.market.models import NIFTY_200
from swing_edge.domain.portfolio.momentum import DEFAULT_MOMENTUM
from swing_edge.domain.risk.costs import CostModel
from swing_edge.entrypoints.jobs.analysts import build_vetoers
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import (
    SqlEventRepository,
    SqlIndexRepository,
    SqlNewsRepository,
    SqlPaperRepository,
    SqlPickListRepository,
    SqlPriceRepository,
    SqlSurveillanceRepository,
    SqlUniverseRepository,
    SqlVetoRepository,
)


def ai_veto_cmd(
    make: Annotated[
        bool, typer.Option(help="Ask the AI which stocks of the latest card to skip.")
    ] = False,
    score: Annotated[bool, typer.Option(help="Show plain v2 vs v2 minus vetoes (paper).")] = False,
) -> None:
    """AI veto (ADR 0013, untested): the AI may only mark card stocks skip. Paper lane."""
    settings = get_settings()
    sessions = make_session_factory(make_engine(settings.database_url))
    stores = PickStores(
        SqlPriceRepository(sessions),
        SqlUniverseRepository(sessions),
        SqlIndexRepository(sessions),
        SqlNewsRepository(sessions),
        SqlEventRepository(sessions),
        SqlPickListRepository(sessions),
        SqlSurveillanceRepository(sessions),
    )
    paper, repo = SqlPaperRepository(sessions), SqlVetoRepository(sessions)
    if score:
        _echo_score(veto_scorecard(paper.cards(), repo, stores, CostModel(), NIFTY_200))
        return
    if make:
        _make(settings, paper, repo, stores)
        return
    saved = repo.all()
    if not saved:
        typer.echo("No AI veto yet. Make one with `swing-edge ai veto --make`.")
        return
    typer.echo(_text(saved[-1]))


def _make(
    settings: Settings, paper: SqlPaperRepository, repo: SqlVetoRepository, stores: PickStores
) -> None:
    latest = paper.latest_card()
    vetoers = build_vetoers(settings)
    if latest is None or not vetoers:
        typer.echo(
            "Need a rebalance card and an AI model (Ollama open, or a Gemini key).", err=True
        )
        raise typer.Exit(code=1)
    result = make_vetoes(latest[0], stores, repo, vetoers, DEFAULT_MOMENTUM)
    if result is None:
        typer.echo(
            "AI not run: no model answered within the rules, or no stock to judge.", err=True
        )
        raise typer.Exit(code=1)
    typer.echo(_text(result))


def _text(v: VetoList) -> str:
    head = f"AI veto for the card of {v.as_of} (UNTESTED; model {v.model}; paper only)"
    if not v.vetoes:
        return f"{head}\n- Nothing skipped. The v2 card stands as it is."
    lines = [head, "The AI may only say skip. It cannot add a stock or set any number."]
    lines += [f"- skip {x.symbol}: {x.reason}" for x in v.vetoes]
    return "\n".join(lines)


def _echo_score(card: VetoScorecard) -> None:
    if not card.plain.periods:
        typer.echo("No AI vetoes to score yet.")
        return
    plain, vetoed = card.plain.equity.iloc[-1] - 1, card.vetoed.equity.iloc[-1] - 1
    bench = card.benchmark.iloc[-1] - 1 if not card.benchmark.empty else float("nan")
    typer.echo(
        f"Plain v2 {plain:+.1%} | v2 minus vetoes {vetoed:+.1%} | Nifty 200 {bench:+.1%} "
        "(after costs; untested)."
    )
    e = card.effect
    if e.vetoed_count:
        gone = "n/a" if e.mean_vetoed is None else f"{e.mean_vetoed:+.1%}"
        kept = "n/a" if e.mean_kept is None else f"{e.mean_kept:+.1%}"
        typer.echo(
            f"{e.vetoed_count} stocks vetoed: mean {gone}; kept stocks: mean {kept} "
            "(before costs). A good veto removes the laggards."
        )
