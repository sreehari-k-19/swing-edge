from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from swing_edge.application.backtest.lab_data import lab_inputs_from
from swing_edge.application.use_cases.strategy_lab import (
    LabSources,
    TrialRequest,
    lab_inputs_for,
    news_mood_panel,
    report_markdown,
    results_soon_panel,
    run_lab_trial,
)
from swing_edge.core.errors import MissingDataError, TrialBudgetError
from swing_edge.domain.lab.spec import Block, Filter, WeightedBlock, momentum_v2_spec
from swing_edge.domain.lab.trials import LabTrial, TrialSource
from swing_edge.domain.market.events import CorporateEvent, EventKind
from swing_edge.infrastructure.persistence.lab_trials import CsvTrialLog
from tests.fakes import MemoryEvents
from tests.unit.application.backtest.test_lab_hook import market

D = [date(2026, 1, 5) + timedelta(days=i) for i in range(10)]


def test_news_mood_is_a_trailing_30_day_mean() -> None:
    frame = pd.DataFrame(
        {
            "known_from": [D[0], D[2], D[0] - timedelta(days=40)],
            "symbol": ["A", "A", "A"],
            "score": [0.6, -0.2, 0.9],
        }
    )
    mood = news_mood_panel(frame, pd.Index(D), ["A", "B"])
    assert mood.at[D[1], "A"] == pytest.approx(0.6)  # the 40-day-old item is outside 30 days
    assert mood.at[D[3], "A"] == pytest.approx(0.2)
    assert pd.isna(mood.at[D[3], "B"])


def test_results_soon_only_after_the_announcement() -> None:
    panel = results_soon_panel([("A", D[8], D[3])], pd.Index(D), ["A"])
    assert not panel.at[D[2], "A"]  # not yet announced
    assert panel.at[D[3], "A"] and panel.at[D[7], "A"]
    assert not panel.at[D[8], "A"]  # the results day itself


class News:
    def __init__(self, total: int, scored: int) -> None:
        self.total, self.scored = total, scored

    def counts(self) -> tuple[int, int]:
        return self.total, self.scored

    def score_frame(self, start: date, end: date) -> pd.DataFrame:
        return pd.DataFrame(columns=["known_from", "symbol", "score"])


def sources(tmp_path: Path, scored: int = 100) -> LabSources:
    ev = CorporateEvent("S00", date(2023, 6, 10), EventKind.RESULTS, date(2023, 6, 1))
    return LabSources(News(100, scored), MemoryEvents([ev]), CsvTrialLog(tmp_path / "t.csv"))  # type: ignore[arg-type]


def test_news_block_needs_coverage(tmp_path: Path) -> None:
    spec = replace(
        momentum_v2_spec(),
        blocks=(WeightedBlock(Block.MOM_6_1, 1.0), WeightedBlock(Block.NEWS_MOOD_30D, 0.3)),
    )
    data = market()
    empty = pd.Series(dtype=float)
    with pytest.raises(MissingDataError, match="95%"):
        lab_inputs_for(spec, data, sources(tmp_path, scored=90), vix=empty, nifty=empty)
    inp = lab_inputs_for(spec, data, sources(tmp_path), vix=empty, nifty=empty)
    assert inp.news_mood is not None and inp.results_soon is None
    with_filter = replace(momentum_v2_spec(), filters=(Filter.NO_RESULTS_10D,))
    assert (
        lab_inputs_for(with_filter, data, sources(tmp_path), vix=empty, nifty=empty).results_soon
        is not None
    )


def request(source: TrialSource, spec=None) -> TrialRequest:  # type: ignore[no-untyped-def]
    s = spec or momentum_v2_spec()
    return TrialRequest(
        s, source, source.value, date(2026, 12, 13), datetime(2026, 12, 13, 10, tzinfo=UTC)
    )


def test_baseline_trial_is_logged_not_counted(tmp_path: Path) -> None:
    data = market()
    bench = pd.Series([1000 * 1.0002**i for i in range(len(data.days))], index=data.days)
    st = sources(tmp_path)
    spec = momentum_v2_spec()  # exactly v2: 20 stocks, buffer 30
    report = run_lab_trial(
        request(TrialSource.BASELINE),
        data,
        lab_inputs_from(data),
        bench,
        st.log,
        variants={"base": spec},
    )
    assert report.trial.verdict == "baseline" and not report.trial.counted
    assert report.used == (0, 50) and len(report.checks) == 7
    pd.testing.assert_series_equal(report.result.oos, report.result.v2_oos)
    manual = run_lab_trial(
        request(TrialSource.MANUAL),
        data,
        lab_inputs_from(data),
        bench,
        st.log,
        variants={"base": spec},
    )
    assert manual.trial.counted and manual.used == (1, 50) and manual.trial.verdict == "fail"
    assert [t.source for t in st.log.all()] == [TrialSource.BASELINE, TrialSource.MANUAL]
    text = report_markdown(manual)
    assert text.startswith("# Lab trial: Momentum v2") and "**FAIL**" in text
    assert "| 2023 |" in text and "| Nifty 200 |" in text


def test_over_budget_refused_before_running(tmp_path: Path) -> None:
    st = sources(tmp_path)
    for i in range(50):
        st.log.append(
            LabTrial(
                datetime(2026, 12, 1, tzinfo=UTC),
                f"h{i}",
                f"s{i}",
                TrialSource.MANUAL,
                "manual",
                True,
                None,
                None,
                None,
                None,
                None,
                "fail",
            )
        )
    with pytest.raises(TrialBudgetError):  # refused before any data is touched
        run_lab_trial(request(TrialSource.LLM), market(), None, pd.Series(dtype=float), st.log)  # type: ignore[arg-type]


def test_pump_filter_needs_delivery(tmp_path: Path) -> None:
    spec = replace(momentum_v2_spec(), filters=(Filter.NO_PUMP,))
    empty = pd.Series(dtype=float)
    with pytest.raises(MissingDataError, match="delivery"):
        lab_inputs_for(spec, market(), sources(tmp_path), vix=empty, nifty=empty)

    class Delivery:
        def delivery_frame(self, start: date, end: date) -> pd.DataFrame:
            return pd.DataFrame({"trade_date": [start], "symbol": ["S00"], "delivery_pct": [10.0]})

    st = replace(sources(tmp_path), delivery=Delivery())  # type: ignore[arg-type]
    inp = lab_inputs_for(spec, market(), st, vix=empty, nifty=empty)
    assert inp.pump is not None and inp.pump.shape == inp.base.closes.shape
