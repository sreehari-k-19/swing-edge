"""Use case: an LLM turns an idea into a lab spec (ADR 0007 step L7). Proposes, never runs."""

from collections.abc import Sequence
from dataclasses import dataclass

from swing_edge.application.ports.models import StrategyProposer
from swing_edge.core.errors import DataSourceError
from swing_edge.core.log import get_logger
from swing_edge.domain.lab.propose import TriedSpec, build_propose_prompt, repeat_of
from swing_edge.domain.lab.spec import StrategySpec

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ProposedSpec:
    spec: StrategySpec
    model: str
    repeat_of: str | None  # an earlier trial with exactly these rules (a re-run, not new)


def propose_spec(
    idea: str, proposers: Sequence[StrategyProposer], tried: Sequence[TriedSpec]
) -> ProposedSpec | None:
    """The first valid answer, flagged when it repeats an earlier trial's rules; else None.

    The prompt shows earlier specs' rules but never their results (ADR 0007).
    """
    prompt = build_propose_prompt(idea, tried)
    for proposer in proposers:
        try:
            spec = proposer.propose(prompt)
        except DataSourceError as exc:
            log.warning("proposer_failed", proposer=proposer.name, error=str(exc))
            continue
        same = repeat_of(spec, tried)
        if same is not None:
            log.warning("proposal_repeats_trial", proposer=proposer.name, repeat_of=same)
        return ProposedSpec(spec, proposer.name, same)
    return None
