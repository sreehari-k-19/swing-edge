from datetime import UTC, datetime

from swing_edge.domain.lab.report import YearRow, trial_report
from swing_edge.domain.lab.spec import momentum_v2_spec
from swing_edge.domain.portfolio.stats import GateCheck, PortfolioStats


def test_report_has_every_section() -> None:
    stats = (
        PortfolioStats(0.132, 0.2, 0.78, 0.248, 5, 8),
        PortfolioStats(0.172, 0.2, 0.91, 0.345, 6, 8),
        PortfolioStats(0.126, 0.16, 0.79, 0.38, 8, 8),
    )
    text = trial_report(
        momentum_v2_spec(),
        "abc123",
        run_at=datetime(2026, 12, 14, 9, 30, tzinfo=UTC),
        source="manual",
        years=[YearRow(2020, "base", -0.01, 0.123)],
        stats=stats,
        checks=[GateCheck("beats_momentum_v2", -0.04, "> 0", False)],
        verdict="fail",
        used=(1, 50),
    )
    assert text.startswith("# Lab trial: Momentum v2")
    assert "**FAIL**" in text and "`abc123`" in text and "Trials this quarter: 1/50" in text
    assert "| This spec | +13.2% | 0.78 | 24.8% | 5/8 |" in text
    assert "| 2020 | -1.0% | +12.3% | base |" in text
    assert "| beats_momentum_v2 | -0.040 | > 0 | FAIL |" in text
    assert '"mom_6_1"' in text
