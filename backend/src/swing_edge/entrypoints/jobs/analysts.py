"""Build the news-check analysts from settings (wiring only)."""

from swing_edge.application.ports.models import (
    NewsAnalyst,
    StrategyProposer,
    TradePicker,
    TradePlanner,
    Vetoer,
)
from swing_edge.core.config import Settings
from swing_edge.core.errors import ConfigError
from swing_edge.core.log import get_logger
from swing_edge.infrastructure.ai.news_analysts import GeminiAnalyst, OllamaAnalyst
from swing_edge.infrastructure.ai.strategy_proposer import LlmStrategyProposer
from swing_edge.infrastructure.ai.trade_picker import LlmTradePicker
from swing_edge.infrastructure.ai.trade_planner import LlmTradePlanner
from swing_edge.infrastructure.ai.vetoer import LlmVetoer

log = get_logger(__name__)


def build_analysts(settings: Settings) -> list[NewsAnalyst]:
    """Analysts in `SWING_LLM_ORDER`; Gemini is skipped (with a warning) without a key."""
    return list(_llms(settings))


def build_pickers(settings: Settings) -> list[TradePicker]:
    """AI stock pickers (ADR 0008) on the same models, same order."""
    return [LlmTradePicker(llm) for llm in _llms(settings)]


def build_planners(settings: Settings) -> list[TradePlanner]:
    """AI full-plan makers (ADR 0009 option C) on the same models, same order."""
    return [LlmTradePlanner(llm) for llm in _llms(settings)]


def build_vetoers(settings: Settings) -> list[Vetoer]:
    """AI vetoers (ADR 0013, remove-only) on the same models, same order."""
    return [LlmVetoer(llm) for llm in _llms(settings)]


def build_proposers(settings: Settings) -> list[StrategyProposer]:
    """Lab spec proposers (ADR 0007 L7) on the same models, same order."""
    return [LlmStrategyProposer(llm) for llm in _llms(settings)]


def _llms(settings: Settings) -> list[GeminiAnalyst | OllamaAnalyst]:
    out: list[GeminiAnalyst | OllamaAnalyst] = []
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
