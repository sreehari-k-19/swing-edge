"""FinBERT sentiment on the local machine (Phase 2 step 3, ADR 0006).

Needs the optional `ai` dependency group (`make setup-ai`). The heavy libraries are
imported only when a scorer is built, so the core system never needs them.
"""

from collections.abc import Sequence
from typing import Any

from swing_edge.core.errors import ConfigError
from swing_edge.core.log import get_logger
from swing_edge.domain.market.news import Sentiment, SentimentLabel

MAX_TOKENS = 256  # filing summaries are short; longer text is cut
BATCH = 64

log = get_logger(__name__)


def ai_libraries_installed() -> bool:
    try:
        import torch  # noqa: F401, PLC0415 - optional dependency
        import transformers  # noqa: F401, PLC0415 - optional dependency
    except ImportError:
        return False
    return True


def sentiment_from_probs(probs: Sequence[float], id2label: dict[int, str]) -> Sentiment:
    """Map one row of class probabilities to a `Sentiment` (label = most likely class)."""
    by_label = {SentimentLabel(id2label[i].lower()): float(p) for i, p in enumerate(probs)}
    label = max(by_label, key=lambda k: by_label[k])
    score = by_label[SentimentLabel.POSITIVE] - by_label[SentimentLabel.NEGATIVE]
    return Sentiment(label, max(-1.0, min(1.0, round(score, 4))))


class FinbertScorer:
    """`SentimentScorer` with a Hugging Face FinBERT model; Apple GPU (MPS) when present."""

    def __init__(self, model_name: str) -> None:
        if not ai_libraries_installed():
            raise ConfigError("AI libraries not installed: run `make setup-ai`")
        import torch  # noqa: PLC0415 - optional dependency
        from transformers import (  # noqa: PLC0415 - optional dependency
            AutoModelForSequenceClassification,
            AutoTokenizer,
        )

        self._torch: Any = torch
        self._device = "mps" if torch.backends.mps.is_available() else "cpu"
        self._tokenizer: Any = AutoTokenizer.from_pretrained(model_name)
        model = AutoModelForSequenceClassification.from_pretrained(model_name)
        self._model: Any = model.eval().to(self._device)
        self._labels = {int(k): str(v) for k, v in model.config.id2label.items()}
        log.info("finbert_ready", model=model_name, device=self._device)

    def score(self, texts: Sequence[str]) -> list[Sentiment]:
        out: list[Sentiment] = []
        for start in range(0, len(texts), BATCH):
            chunk = list(texts[start : start + BATCH])
            with self._torch.no_grad():
                enc = self._tokenizer(
                    chunk,
                    padding=True,
                    truncation=True,
                    max_length=MAX_TOKENS,
                    return_tensors="pt",
                ).to(self._device)
                probs = self._torch.softmax(self._model(**enc).logits, dim=-1).cpu().tolist()
            out += [sentiment_from_probs(row, self._labels) for row in probs]
        return out
