import pytest

from swing_edge.core.errors import ConfigError
from swing_edge.domain.market.news import SentimentLabel
from swing_edge.infrastructure.ai import finbert
from swing_edge.infrastructure.ai.finbert import FinbertScorer, sentiment_from_probs

ID2LABEL = {0: "positive", 1: "negative", 2: "neutral"}  # ProsusAI/finbert order


def test_probs_to_sentiment() -> None:
    s = sentiment_from_probs([0.883, 0.016, 0.101], ID2LABEL)
    assert s.label is SentimentLabel.POSITIVE and s.score == pytest.approx(0.867)
    n = sentiment_from_probs([0.012, 0.768, 0.220], ID2LABEL)
    assert n.label is SentimentLabel.NEGATIVE and n.score == pytest.approx(-0.756)
    z = sentiment_from_probs([0.022, 0.038, 0.940], {0: "Positive", 1: "Negative", 2: "Neutral"})
    assert z.label is SentimentLabel.NEUTRAL


def test_scorer_needs_the_ai_group(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(finbert, "ai_libraries_installed", lambda: False)
    with pytest.raises(ConfigError, match="make setup-ai"):
        FinbertScorer("ProsusAI/finbert")


@pytest.mark.ai
def test_real_finbert_reads_filings() -> None:
    scorer = FinbertScorer("ProsusAI/finbert")
    good, bad, plain = scorer.score(
        [
            "Orders. ABC Limited won an order of Rs 1,200 crore.",
            "Resignation of Director/KMP/SMP. XYZ Limited: its CFO resigned with immediate effect.",
            "Copy of Newspaper Publication. PQR Limited: copy of newspaper publication.",
        ]
    )
    assert good.label is SentimentLabel.POSITIVE and good.score > 0.5
    assert bad.label is SentimentLabel.NEGATIVE and bad.score < -0.3
    assert plain.label is SentimentLabel.NEUTRAL
