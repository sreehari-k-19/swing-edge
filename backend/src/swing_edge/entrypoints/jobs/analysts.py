"""Build the news-check analysts from settings (wiring only)."""

from swing_edge.application.ports.models import NewsAnalyst
from swing_edge.core.config import Settings
from swing_edge.core.errors import ConfigError
from swing_edge.core.log import get_logger
from swing_edge.infrastructure.ai.news_analysts import GeminiAnalyst, OllamaAnalyst

log = get_logger(__name__)


def build_analysts(settings: Settings) -> list[NewsAnalyst]:
    """Analysts in `SWING_LLM_ORDER`; Gemini is skipped (with a warning) without a key."""
    out: list[NewsAnalyst] = []
    for name in (n.strip() for n in settings.llm_order.split(",") if n.strip()):
        if name == "gemini":
            key = settings.gemini_api_key
            if key is None or key.get_secret_value() in ("", "changeme"):
                log.warning("analyst_skipped", analyst="gemini", reason="no SWING_GEMINI_API_KEY")
                continue
            try:
                out.append(GeminiAnalyst(key.get_secret_value(), settings.gemini_model))
            except ConfigError as exc:
                log.warning("analyst_skipped", analyst="gemini", reason=str(exc))
        elif name == "ollama":
            out.append(OllamaAnalyst(settings.ollama_url, settings.ollama_model))
        else:
            log.warning("analyst_unknown", analyst=name)
    return out
