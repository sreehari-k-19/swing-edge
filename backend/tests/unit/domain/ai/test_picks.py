from datetime import date, timedelta

import pandas as pd
import pytest

from swing_edge.core.errors import InvalidModelError
from swing_edge.domain.ai.picks import (
    AiPick,
    AiPickList,
    PickAdvice,
    PickFacts,
    SizeHint,
    TimingHint,
    advice_summary,
    build_picks_prompt,
    pick_list_text,
    scorecard,
)

D = date(2026, 12, 31)


def facts(symbol: str, rank: int) -> PickFacts:
    return PickFacts(
        symbol=symbol,
        rank=rank,
        ret_1m=0.05,
        ret_3m=0.22,
        mom_6_1=0.6,
        below_high=0.03,
        vol_60=0.35,
        maxdd_3m=-0.12,
        turnover_trend=1.4,
        filings_90d=6,
        negative_filings_90d=1,
        mood_90d=0.12,
        next_event=(date(2027, 1, 12), "results"),
    )


def pick(symbol: str, conviction: float = 0.6) -> AiPick:
    return AiPick(
        symbol, conviction, ("strong trend",), ("very volatile",), ("results soon",), "ok"
    )


def test_prompt_lists_pool_facts_and_forbids_prices() -> None:
    p = build_picks_prompt(D, "bullish", [facts("ABC", 1), facts("XYZ", 2)], 5)
    assert "Pick exactly 5" not in p and "Pick up to 2" in p  # never more than the pool
    assert "ABC | rank 1 | 1m +5% | 3m +22% | 6-1 +60%" in p
    assert "results 2027-01-12" in p and "regime: bullish" in p
    for word in ("quantity", "price target", "stop"):
        assert f"Do not give any {word}" in p or word in p.split("Rules:")[1]
    assert "capital" not in p.split("Stocks (")[1]


def test_pick_list_validation() -> None:
    AiPickList(D, "bullish", (pick("ABC"), pick("XYZ")), "ollama:x", "h")
    with pytest.raises(InvalidModelError):
        AiPickList(D, "bullish", (pick("ABC"), pick("ABC")), "m", "h")
    with pytest.raises(InvalidModelError):
        pick("ABC", conviction=1.2)


def days(n: int) -> list[date]:
    return [d for d in (date(2026, 1, 1) + timedelta(days=i) for i in range(n)) if d.weekday() < 5]


def test_scorecard_chains_periods_with_costs() -> None:
    dd = days(120)
    opens = pd.DataFrame({"A": 100.0, "B": 100.0}, index=dd)
    t1 = dd[20]
    t2 = dd[45]
    opens.loc[dd[21] :, "A"] = 100.0
    opens.loc[dd[46] :, "A"] = 110.0  # A +10% by the second fill
    opens.loc[dd[46] :, "B"] = 90.0  # B -10%
    lists = [(t1, ("A", "B")), (t2, ("A",))]
    cost = 0.004
    periods, equity = scorecard(lists, opens, opens, dd, round_trip_cost=cost)
    first, second = periods
    assert first.fill_day == dd[21] and first.exit_day == dd[46] and not first.is_open
    assert first.ret == pytest.approx(0.0 - cost)  # +10% and -10%: flat, minus costs
    assert second.is_open and second.exit_day == dd[-1]
    assert second.ret == pytest.approx(0.0 - cost)  # A flat after the second fill
    assert equity.iloc[-1] == pytest.approx((1 - cost) ** 2)


def test_scorecard_delisted_stock_exits_at_last_close() -> None:
    dd = days(60)
    opens = pd.DataFrame({"A": 100.0, "B": 100.0}, index=dd)
    closes = opens.copy()
    closes.loc[dd[30] :, "B"] = float("nan")
    opens.loc[dd[30] :, "B"] = float("nan")
    closes.loc[dd[29], "B"] = 50.0  # collapsed, then stopped trading
    periods, _ = scorecard([(dd[5], ("A", "B"))], opens, closes, dd, round_trip_cost=0.0)
    assert periods[0].ret == pytest.approx((0.0 + -0.5) / 2)


def test_scorecard_empty() -> None:
    periods, equity = scorecard([], pd.DataFrame(), pd.DataFrame(), [], round_trip_cost=0.0)
    assert periods == [] and equity.empty


def test_pick_list_text_is_labelled_untested() -> None:
    lst = AiPickList(D, "bullish", (pick("ABC", 0.4), pick("XYZ", 0.8)), "ollama:qwen3:8b", "h")
    text = pick_list_text(lst)
    assert text.startswith("AI picks for 2026-12-31 (UNTESTED - check each one yourself")
    assert "Equal weight 50% each" in text
    assert text.index("- XYZ (conviction 80%)") < text.index("- ABC (conviction 40%)")
    assert "for: strong trend" in text and "against: very volatile" in text
    empty = pick_list_text(AiPickList(D, None, (), "m", "h"))
    assert "picked nothing" in empty and empty.endswith("Paper trading only.")


def advised(symbol: str, timing: TimingHint, size: SizeHint) -> AiPick:
    a = PickAdvice(
        timing, "results soon", size, "volatile", "a close below the 50-day average", "1 month"
    )
    return AiPick(symbol, 0.6, (), (), (), "ok", a)


def test_advice_text_and_summary() -> None:
    lst = AiPickList(D, "bullish", (advised("A", TimingHint.WAIT, SizeHint.SMALLER),), "m", "h")
    text = pick_list_text(lst)
    assert "AI advice (plan unchanged): timing wait (results soon); size smaller (volatile)" in text
    assert "stop idea: a close below the 50-day average" in text
    dd = days(90)
    opens = pd.DataFrame({"A": 100.0, "B": 100.0}, index=dd)
    t1, t2 = dd[10], dd[40]
    opens.loc[dd[11] :, "A"] = 100.0
    opens.loc[dd[41] :, "A"] = 90.0  # the "wait" stock fell 10% in the first month
    opens.loc[dd[41] :, "B"] = 105.0
    lists = [
        AiPickList(
            t1,
            None,
            (
                advised("A", TimingHint.WAIT, SizeHint.SMALLER),
                advised("B", TimingHint.NOW, SizeHint.NORMAL),
            ),
            "m",
            "h1",
        ),
        AiPickList(t2, None, (advised("B", TimingHint.NOW, SizeHint.NORMAL),), "m", "h2"),
    ]
    periods, _ = scorecard(
        [(pl.as_of, tuple(p.symbol for p in pl.picks)) for pl in lists],
        opens,
        opens,
        dd,
        round_trip_cost=0.0,
    )
    assert dict(periods[0].stock_returns) == pytest.approx({"A": -0.10, "B": 0.05})
    by = {g.label: g for g in advice_summary(lists, periods)}
    assert by["timing: wait"].mean_return == pytest.approx(-0.10) and by["timing: wait"].count == 1
    assert by["size: normal"].count == 2  # B in both lists
    assert by["size: smaller"].worst_return == pytest.approx(-0.10)
