from decimal import Decimal

from swing_edge.application.ports.repositories import PaperPosition
from swing_edge.application.use_cases.portfolio_risk import portfolio_risk
from swing_edge.domain.market.models import NIFTY_50
from tests.unit.application.test_ai_picks import pick_stores
from tests.unit.application.test_paper import DAYS, Paper


def test_no_holdings_gives_none() -> None:
    st = pick_stores()
    assert portfolio_risk(Paper(), st.prices, st.indices, NIFTY_50) is None


def test_two_holdings_with_flat_returns_have_no_correlation_pairs() -> None:
    st, paper = pick_stores(), Paper()
    paper.pos = {s: PaperPosition(s, 10, DAYS[0], Decimal(100)) for s in ("UP", "MID")}
    risk = portfolio_risk(paper, st.prices, st.indices, NIFTY_50)
    assert risk is not None and risk.holdings == 2
    assert risk.volatility is not None and risk.beta is not None
    assert risk.pairs == ()  # constant growth has no variance, so no correlation


def test_holding_without_any_price_history_gives_none() -> None:
    st, paper = pick_stores(), Paper()
    paper.pos = {"GHOST": PaperPosition("GHOST", 10, DAYS[0], Decimal(100))}
    assert portfolio_risk(paper, st.prices, st.indices, NIFTY_50) is None
