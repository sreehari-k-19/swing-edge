from datetime import date
from pathlib import Path

import pytest

from swing_edge.core.errors import DataSourceError
from swing_edge.domain.market.adjustment import ActionKind, GapSuspect
from swing_edge.infrastructure.market_data.manual_actions import (
    read_confirmed_gaps,
    read_manual_actions,
    write_manual_template,
    write_suspects,
)


def test_missing_file_is_empty(tmp_path: Path) -> None:
    assert read_manual_actions(tmp_path / "none.csv") == []


def test_template_then_rows(tmp_path: Path) -> None:
    path = tmp_path / "manual" / "corp_actions.csv"
    write_manual_template(path)
    write_manual_template(path)  # idempotent
    with path.open("a") as f:
        f.write("ABC,2020-03-23,Bonus,2\n")
    [action] = read_manual_actions(path)
    assert (action.symbol, action.ex_date, action.kind, action.ratio, action.source) == (
        "ABC",
        date(2020, 3, 23),
        ActionKind.BONUS,
        2.0,
        "manual",
    )


@pytest.mark.parametrize(
    "row", ["ABC,2020-13-01,split,2", "ABC,2020-03-23,merger,2", "abc,2020-03-23,split,2"]
)
def test_bad_row_names_line(tmp_path: Path, row: str) -> None:
    path = tmp_path / "c.csv"
    path.write_text(f"symbol,ex_date,kind,ratio\n{row}\n")
    with pytest.raises(DataSourceError, match=r"c\.csv:2"):
        read_manual_actions(path)


def test_write_suspects(tmp_path: Path) -> None:
    path = tmp_path / "review" / "s.csv"
    write_suspects(
        path,
        [
            GapSuspect("ABC", date(2020, 3, 23), 100.0, 50.5, 1.98019, 2.0),
            GapSuspect("XYZ", date(2020, 3, 23), 100.0, 60.0, 1.6667, None),
        ],
    )
    lines = path.read_text().splitlines()
    assert lines[0] == "symbol,ex_date,prev_close,open,implied_ratio,matched_ratio"
    assert lines[1] == "ABC,2020-03-23,100.0,50.5,1.9802,2.0"
    assert lines[2].endswith(",1.6667,")


def test_new_kinds_and_confirmed_gaps(tmp_path: Path) -> None:
    actions = tmp_path / "corp_actions.csv"
    actions.write_text(
        "symbol,ex_date,kind,ratio\nSTAR,2024-12-20,demerger,2.083\n"
        "ASTERDM,2024-04-23,special_dividend,1.2931\n"
    )
    kinds = [a.kind for a in read_manual_actions(actions)]
    assert kinds == [ActionKind.DEMERGER, ActionKind.SPECIAL_DIVIDEND]
    confirmed = tmp_path / "confirmed_gaps.csv"
    assert read_confirmed_gaps(confirmed) == frozenset()
    confirmed.write_text("symbol,ex_date,note\nXYZ,2020-03-23,real crash\n")
    keep = read_confirmed_gaps(confirmed)
    assert keep == {("XYZ", date(2020, 3, 23))}
    path = tmp_path / "s.csv"
    write_suspects(
        path,
        [
            GapSuspect("ABC", date(2020, 3, 23), 100.0, 50.5, 1.98019, 2.0),
            GapSuspect("XYZ", date(2020, 3, 23), 100.0, 60.0, 1.6667, None),
        ],
        keep,
    )
    assert [line.split(",")[0] for line in path.read_text().splitlines()[1:]] == ["ABC"]
    confirmed.write_text("symbol,ex_date,note\nXYZ,not-a-date,x\n")
    with pytest.raises(DataSourceError, match=":2: bad row"):
        read_confirmed_gaps(confirmed)
