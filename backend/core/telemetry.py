"""Thread-safe runtime and provider telemetry exposed to the local UI."""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from typing import Any


class RuntimeTelemetry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at = time.monotonic()
        self._data: dict[str, Any] = {
            "provider": "unknown",
            "model": "unknown",
            "stt_provider": "unknown",
            "tts_provider": "unknown",
            "status": "ready",
            "request_count": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "last_latency_ms": None,
            "last_request_at": None,
            "last_error_code": None,
            "last_error_message": None,
        }

    def configure(self, *, provider: str, model: str, stt_provider: str, tts_provider: str) -> None:
        with self._lock:
            self._data.update(
                provider=provider,
                model=model,
                stt_provider=stt_provider,
                tts_provider=tts_provider,
                status="ready",
            )

    def set_model(self, model: str) -> None:
        """Update only the active runtime model after an automatic fallback."""
        with self._lock:
            self._data["model"] = model

    def record_success(self, *, input_tokens: int, output_tokens: int, total_tokens: int, latency_ms: int) -> None:
        with self._lock:
            self._data["request_count"] += 1
            self._data["input_tokens"] += max(0, input_tokens)
            self._data["output_tokens"] += max(0, output_tokens)
            self._data["total_tokens"] += max(0, total_tokens)
            self._data["last_latency_ms"] = max(0, latency_ms)
            self._data["last_request_at"] = datetime.now(UTC).isoformat()
            self._data["last_error_code"] = None
            self._data["last_error_message"] = None
            self._data["status"] = "available"

    def record_error(self, *, code: str, message: str, latency_ms: int) -> None:
        with self._lock:
            self._data["request_count"] += 1
            self._data["last_latency_ms"] = max(0, latency_ms)
            self._data["last_request_at"] = datetime.now(UTC).isoformat()
            self._data["last_error_code"] = code
            self._data["last_error_message"] = message[:240]
            self._data["status"] = "quota_exceeded" if code == "quota_exceeded" else "error"

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            data = dict(self._data)
        data["uptime_seconds"] = int(time.monotonic() - self._started_at)
        return data


runtime_telemetry = RuntimeTelemetry()
