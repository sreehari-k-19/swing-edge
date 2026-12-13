from dataclasses import replace
from datetime import date

from swing_edge.domain.ai.explainer import Action, LineFacts, explain

BUY = LineFacts(
    "ABC", Action.BUY, 4, 284, 30, 0.38, 0.03, 0.28, 5, 0.2, (date(2027, 1, 8), "results")
)


def test_buy_reason_has_every_fact() -> None:
    assert explain(BUY) == (
        "Buy: momentum rank 4 of 284 (6-month return, skipping the last month: +38%), "
        "3% below its 52-week high, volatility 28% a year. "
        "5 filings in 30 days, mood +0.20. Results on 2027-01-08."
    )


def test_keep_and_missing_facts() -> None:
    keep = replace(
        BUY,
        action=Action.KEEP,
        rank=12,
        momentum=None,
        below_high=0.001,
        volatility=None,
        filings=1,
        mood=None,
        next_event=(date(2027, 1, 9), "ex_date"),
    )
    assert explain(keep) == (
        "Keep: momentum rank 12 of 284, still inside the buffer (sold below rank 30), "
        "at its 52-week high. 1 filing in 30 days. Ex date on 2027-01-09."
    )
    quiet = replace(BUY, filings=0, next_event=None)
    assert explain(quiet).endswith("volatility 28% a year.")


def test_sell_reasons() -> None:
    assert explain(replace(BUY, action=Action.SELL, rank=41)) == (
        "Sell: rank fell to 41 of 284 (held stocks are sold below rank 30)."
    )
    assert explain(replace(BUY, action=Action.SELL, rank=None)).startswith("Sell: no longer ranked")
