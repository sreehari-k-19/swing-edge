from datetime import date
from pathlib import Path

import pytest

from swing_edge.domain.market.adjustment import ActionKind, CorporateAction
from swing_edge.infrastructure.persistence import migrations
from swing_edge.infrastructure.persistence.db import make_engine, make_session_factory
from swing_edge.infrastructure.persistence.repositories import SqlCorporateActionRepository

pytestmark = pytest.mark.integration


def test_replace_and_read(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 't.db'}"
    migrations.upgrade(url)
    repo = SqlCorporateActionRepository(make_session_factory(make_engine(url)))
    a1 = CorporateAction("ABC", date(2024, 10, 28), ActionKind.BONUS, 2.0, "manual")
    a2 = CorporateAction("ABC", date(2017, 9, 7), ActionKind.SPLIT, 2.0, "yfinance")
    repo.replace_for_symbol("ABC", [a1, a2])
    assert repo.actions_for("ABC") == [a2, a1]
    repo.replace_for_symbol("ABC", [a1])
    assert repo.actions_for("ABC") == [a1]
    assert repo.actions_for("XYZ") == []
