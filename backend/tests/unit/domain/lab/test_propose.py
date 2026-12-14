from swing_edge.domain.lab.propose import (
    BLOCK_HELP,
    MAX_TRIED,
    TriedSpec,
    build_propose_prompt,
    repeat_of,
    rules_line,
)
from swing_edge.domain.lab.spec import (
    Block,
    Filter,
    MarketGuard,
    SizeMode,
    StrategySpec,
    WeightedBlock,
    momentum_v2_spec,
)

CALM = StrategySpec(
    name="Calm momentum",
    idea="momentum but calm",
    blocks=(WeightedBlock(Block.MOM_6_1, 1.0), WeightedBlock(Block.VOL_60, -0.4)),
    filters=(Filter.ABOVE_DMA200,),
    stop_pct=0.2,
    hold_months=2,
    size_mode=SizeMode.INVERSE_VOL,
    market_guard=MarketGuard.VIX_RISING,
)


def test_prompt_has_idea_catalogue_and_limits() -> None:
    p = build_propose_prompt("  avoid stocks with bad news  ", [])
    assert "User idea: avoid stocks with bad news" in p
    assert all(f"- {b.value}:" in p for b in Block) and set(BLOCK_HELP) == set(Block)
    assert "top_n 15 to 20" in p and "stop_pct 0.1 to 0.3" in p and "hold_months 1 to 3" in p
    assert "Already tried" not in p


def test_rules_line_shows_every_rule() -> None:
    line = rules_line(CALM)
    assert line == (
        "mom_6_1 +1.0, vol_60 -0.4 | filters: above_dma200 | top 20, sell below 30"
        " | stop 20% | hold 2 months | size inverse_vol | guard vix_rising"
    )
    assert rules_line(momentum_v2_spec()) == "mom_6_1 +1.0 | top 20, sell below 30"


def test_prompt_lists_tried_rules_newest_first_capped_and_no_results() -> None:
    tried = [TriedSpec(f"idea {i}", momentum_v2_spec()) for i in range(MAX_TRIED + 5)]
    tried.append(TriedSpec("Calm momentum", CALM))
    tried.append(TriedSpec("lost file", None))
    p = build_propose_prompt("x", tried)
    assert "Already tried (rules only" in p
    assert f"- Calm momentum: {rules_line(CALM)}" in p
    assert "- lost file: rules not saved" in p
    assert "- idea 0:" not in p  # only the newest MAX_TRIED
    for word in ("CAGR", "Sharpe", "drawdown of", "return of", "passed", "failed", "candidate"):
        assert word not in p


def test_repeat_of_matches_rules_not_names() -> None:
    renamed = StrategySpec(
        name="Totally new name",
        idea="different words",
        blocks=(WeightedBlock(Block.VOL_60, -0.4), WeightedBlock(Block.MOM_6_1, 1.0)),
        filters=CALM.filters,
        stop_pct=0.2,
        hold_months=2,
        size_mode=SizeMode.INVERSE_VOL,
        market_guard=MarketGuard.VIX_RISING,
    )
    tried = [TriedSpec("v2", momentum_v2_spec()), TriedSpec("Calm momentum", CALM)]
    assert repeat_of(renamed, tried) == "Calm momentum"
    assert repeat_of(momentum_v2_spec(), [TriedSpec("Calm momentum", CALM)]) is None
    assert repeat_of(CALM, [TriedSpec("lost", None)]) is None
