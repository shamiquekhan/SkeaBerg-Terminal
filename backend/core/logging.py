"""Structured audit logging.

Every HTTP request and tool call should leave a machine-readable record without
logging secrets or portfolio contents. The format is one JSON object per line so
it can be shipped to any collector; a file handler rotates at 10 MB.

This is deliberately stdlib-only: the project should not grow a logging
framework for one process. ``SKEABERG_LOG_JSON=false`` falls back to a compact text
format for local debugging.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from backend.core.config import settings

_CONFIGURED = False
_EXTRA_FIELDS = (
    "request_id",
    "method",
    "path",
    "status",
    "duration_ms",
    "client",
    "tool",
    "error",
    "user_agent",
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in _EXTRA_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, separators=(",", ":"))


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = (
            f"{datetime.fromtimestamp(record.created, UTC).strftime('%H:%M:%S')} "
            f"{record.levelname:<5} {record.name:<18} {record.getMessage()}"
        )
        extras = [
            f"{field}={getattr(record, field)}"
            for field in _EXTRA_FIELDS
            if hasattr(record, field)
        ]
        if extras:
            base += " " + " ".join(extras)
        if record.exc_info:
            base += "\n" + self.formatException(record.exc_info)
        return base


def configure_logging() -> None:
    """Configure the ``skeaberg`` logger once. Safe to call from API and MCP."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    level = getattr(logging, settings().log_level.upper(), logging.INFO)
    logger = logging.getLogger("skeaberg")
    logger.setLevel(level)
    logger.propagate = False
    logger.handlers.clear()

    formatter: logging.Formatter = (
        JsonFormatter() if settings().log_json else TextFormatter()
    )
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(formatter)
    logger.addHandler(console)

    if settings().log_file:
        path = Path(settings().log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            path, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    _CONFIGURED = True


def reset_logging() -> None:
    """Drop handlers so tests can reconfigure from a clean state."""
    global _CONFIGURED
    logger = logging.getLogger("skeaberg")
    logger.handlers.clear()
    _CONFIGURED = False


def get_logger(name: str = "") -> logging.Logger:
    configure_logging()
    return logging.getLogger(f"skeaberg.{name}" if name else "skeaberg")
