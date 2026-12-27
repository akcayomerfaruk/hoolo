"""Structured application logging with rotation and basic secret redaction."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import ClassVar

_SECRET_PATTERNS = (
    re.compile(r"(?i)\bBearer\s+[^\s]+"),
    re.compile(r"(?i)\b(api[_-]?key|token|secret)\s*[=:]\s*[^\s,;]+"),
)


def redact_secrets(value: str) -> str:
    cleaned = value
    for pattern in _SECRET_PATTERNS:
        if "bearer" in pattern.pattern.casefold():
            cleaned = pattern.sub("Bearer ***", cleaned)
        else:
            cleaned = pattern.sub(lambda match: f"{match.group(1)}=***", cleaned)
    return cleaned


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class HumanConsoleFormatter(logging.Formatter):
    """Keep the live terminal readable while the file log stays structured."""

    _LEVEL_LABELS: ClassVar[dict[int, str]] = {
        logging.DEBUG: "AYRINTI",
        logging.INFO: "BİLGİ",
        logging.WARNING: "UYARI",
        logging.ERROR: "HATA",
        logging.CRITICAL: "KRİTİK",
    }

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        level = self._LEVEL_LABELS.get(record.levelno, record.levelname)
        message = redact_secrets(record.getMessage())
        return f"[{timestamp}] [{level:<7}] {message}"


class ConsoleNoiseFilter(logging.Filter):
    """Hide framework chatter from the live view without dropping it from JSON logs."""

    _UVICORN_PREFIXES = (
        "Started server process",
        "Waiting for application startup",
        "Application startup complete",
        "Uvicorn running on",
        "connection open",
        "connection closed",
    )

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name.startswith(("httpx", "httpcore")):
            return False
        if record.name == "uvicorn.access":
            return False
        if record.name == "uvicorn.error":
            message = record.getMessage()
            if message.startswith(self._UVICORN_PREFIXES) or "WebSocket /ws" in message:
                return False
        return True


def configure_logging(
    log_directory: Path,
    *,
    debug: bool = False,
    max_bytes: int = 5 * 1024 * 1024,
    backup_count: int = 3,
) -> Path:
    log_directory.mkdir(parents=True, exist_ok=True)
    log_path = log_directory / "hoolo.jsonl"
    formatter = JsonLogFormatter()

    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    for handler in list(root.handlers):
        if getattr(handler, "_hoolo_managed", False):
            root.removeHandler(handler)
            handler.close()

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=max(1024, max_bytes),
        backupCount=max(1, backup_count),
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler._hoolo_managed = True  # type: ignore[attr-defined]
    root.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(HumanConsoleFormatter())
    console_handler.addFilter(ConsoleNoiseFilter())
    console_handler._hoolo_managed = True  # type: ignore[attr-defined]
    root.addHandler(console_handler)
    return log_path
