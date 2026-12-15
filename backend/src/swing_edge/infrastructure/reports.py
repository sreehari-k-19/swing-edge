"""CSV files for human review (data/review/)."""

import csv
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pandas as pd

from swing_edge.application.backtest.engine import ClosedTrade
from swing_edge.domain.market.validation import DataIssue

_ISSUE_COLUMNS = ("day", "severity", "kind", "symbol", "detail")


def write_issues(path: Path, issues: Sequence[DataIssue]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(_ISSUE_COLUMNS)
        for i in issues:
            writer.writerow(
                [i.day.isoformat(), i.severity.value, i.kind.value, i.symbol or "", i.detail]
            )


_TRADE_COLUMNS = (
    "symbol", "signal_date", "regime", "score", "entry_date", "entry_price", "quantity",
    "stop_loss", "target", "exit_date", "exit_price", "exit_reason", "costs", "net_pnl", "r",
)  # fmt: skip


def write_trades(path: Path, trades: Sequence[ClosedTrade]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(_TRADE_COLUMNS)
        for ct in trades:
            t = ct.trade
            writer.writerow([
                t.symbol, ct.signal_date, ct.regime.value, ct.score, t.entry_date, t.entry_price,
                t.quantity, t.stop_loss, t.target, t.exit_date, t.exit_price,
                t.exit_reason.value if t.exit_reason else "", t.costs, t.net_pnl, t.r_multiple,
            ])  # fmt: skip


def write_equity(path: Path, equity: pd.Series) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    equity.rename("equity").to_csv(path, index_label="date")


def index_yields(folder: Path, name: str, days: list[date]) -> tuple[pd.Series, pd.Series]:
    """(close, dividend yield %) of one index from the cached NSE daily index files."""
    closes: dict[date, float] = {}
    yields: dict[date, float] = {}
    for day in days:
        path = folder / f"{day.year}" / f"{day:%Y%m%d}.csv"
        if not path.exists():
            continue
        with path.open(newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                if row.get("Index Name", "").strip().lower() == name.lower():
                    close = row.get("Closing Index Value", "")
                    if close not in ("", "-"):
                        closes[day] = float(close)
                    if row.get("Div Yield", "") not in ("", "-"):
                        yields[day] = float(row["Div Yield"])
                    break
    return pd.Series(closes, dtype=float), pd.Series(yields, dtype=float)
