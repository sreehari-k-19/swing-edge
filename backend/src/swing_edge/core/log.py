"""Structured logging. Call `configure_logging` once at program start.

Named `log.py`, not `logging.py`, so it does not shadow the standard library module.
"""

import logging
import sys
from typing import cast

import structlog
from structlog.typing import FilteringBoundLogger, Processor


def configure_logging(level: str = "INFO", *, json: bool = True) -> None:
    """JSON lines to stderr (or pretty console output when `json=False`)."""
    processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]
    if json:
        processors += [structlog.processors.format_exc_info, structlog.processors.JSONRenderer()]
    else:
        processors.append(structlog.dev.ConsoleRenderer())

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelNamesMapping()[level.upper()]
        ),
        logger_factory=_stderr_logger,
        cache_logger_on_first_use=False,
    )


def _stderr_logger(*_args: object) -> structlog.PrintLogger:
    # Look up sys.stderr on each call, so redirected streams (tests, daemons) are respected.
    return structlog.PrintLogger(sys.stderr)


def get_logger(name: str) -> FilteringBoundLogger:
    """Logger tagged with the module name. Safe at module level: config is read lazily."""
    return cast(FilteringBoundLogger, structlog.get_logger(module=name))
