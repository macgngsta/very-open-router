"""Structured logging configuration using structlog.

Wraps stdlib logging so existing `logging.getLogger(__name__)` calls
automatically get structlog processing.  Output format is controlled by
the ``LOG_FORMAT`` environment variable:

- ``json``  → one JSON object per line (production / machine-readable)
- ``console`` → coloured, human-friendly output (development, default)
"""

from __future__ import annotations

import logging
import os
import sys

import structlog


def setup_logging(*, level: str = "INFO", log_format: str | None = None) -> None:
    """Configure structlog + stdlib integration.

    Parameters
    ----------
    level:
        Root log level (DEBUG, INFO, WARNING, …).
    log_format:
        ``"json"`` or ``"console"``.  Falls back to ``LOG_FORMAT`` env var
        then ``"console"``.
    """
    log_format = (log_format or os.getenv("LOG_FORMAT", "console")).lower()

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    if log_format == "json":
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer()

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
        foreign_pre_chain=shared_processors,
    )

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Suppress noisy libraries
    for name in ("httpx", "httpcore", "urllib3", "botocore", "boto3"):
        logging.getLogger(name).setLevel(logging.WARNING)


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a structlog-bound logger (convenience wrapper)."""
    return structlog.get_logger(name)
