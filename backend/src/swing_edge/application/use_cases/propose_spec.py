"""Use case: an LLM turns an idea into a lab spec (ADR 0007 step L7). Proposes, never runs."""

from collections.abc import Sequence

from swing_edge.application.ports.models import StrategyProposer
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.lab.propose import build_propose_prompt
from swing_edge.domain.lab.spec import StrategySpec

log = get_logger(__name__)


def propose_spec(
    idea: str, proposers: Sequence[StrategyProposer], tried: Sequence[str]
) -> tuple[StrategySpec, str] | None:
    """(spec, model name) from the first proposer that answers validly, else None."""
    prompt = build_propose_prompt(idea, tried)
    for proposer in proposers:
        try:
            return proposer.propose(prompt), proposer.name
        except DataSourceError as exc:
            log.warning("proposer_failed", proposer=proposer.name, error=str(exc))
    return None
