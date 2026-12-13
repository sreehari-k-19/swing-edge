from swing_edge.domain.lab.propose import BLOCK_HELP, MAX_TRIED_NAMES, build_propose_prompt
from swing_edge.domain.lab.spec import Block


def test_prompt_has_idea_catalogue_and_limits() -> None:
    p = build_propose_prompt("  avoid stocks with bad news  ", [])
    assert "User idea: avoid stocks with bad news" in p
    assert all(f"- {b.value}:" in p for b in Block) and set(BLOCK_HELP) == set(Block)
    assert "top_n 15 to 20" in p and "stop_pct 0.1 to 0.3" in p and "hold_months 1 to 3" in p
    assert "Already tried" not in p


def test_prompt_lists_recent_names_but_no_results() -> None:
    names = [f"idea {i}" for i in range(MAX_TRIED_NAMES + 5)]
    p = build_propose_prompt("x", names)
    assert "- idea 44" in p and "- idea 0\n" not in p  # only the newest 40
    for word in ("CAGR", "Sharpe", "return of", "passed", "failed"):
        assert word not in p
