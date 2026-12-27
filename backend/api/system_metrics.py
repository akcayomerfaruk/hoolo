"""Computer, process and provider measurements for the status panel."""

from __future__ import annotations

import threading
import time
from typing import Any

import psutil

import actions as tool_registry
from api.connection import manager
from core.telemetry import runtime_telemetry


class NetworkSampler:
    """Turns ever-growing byte counters into a rate between two samples."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._previous: tuple[float, int, int] | None = None

    def sample(self, psutil_module: Any = psutil) -> dict[str, float]:
        now = time.monotonic()
        counters = psutil_module.net_io_counters()
        current = (now, int(counters.bytes_recv), int(counters.bytes_sent))
        with self._lock:
            previous, self._previous = self._previous, current
        elapsed = now - previous[0] if previous else 0.0
        if previous is None or elapsed <= 0:
            return {"network_download_kbps": 0.0, "network_upload_kbps": 0.0}
        return {
            "network_download_kbps": round(max(0, current[1] - previous[1]) / elapsed / 1024, 1),
            "network_upload_kbps": round(max(0, current[2] - previous[2]) / elapsed / 1024, 1),
        }


network_sampler = NetworkSampler()


def battery_snapshot(psutil_module: Any = psutil) -> dict[str, Any]:
    try:
        battery = psutil_module.sensors_battery()
    except (AttributeError, OSError, RuntimeError):
        battery = None
    if battery is None:
        return {"battery_percent": None, "battery_plugged": None, "battery_seconds_left": None}

    seconds_left = getattr(battery, "secsleft", None)
    unknown = {
        getattr(psutil_module, "POWER_TIME_UNKNOWN", -1),
        getattr(psutil_module, "POWER_TIME_UNLIMITED", -2),
    }
    known = isinstance(seconds_left, (int, float)) and seconds_left not in unknown and seconds_left >= 0
    return {
        "battery_percent": round(float(battery.percent), 1),
        "battery_plugged": bool(battery.power_plugged),
        "battery_seconds_left": int(seconds_left) if known and seconds_left is not None else None,
    }


def system_snapshot() -> dict[str, Any]:
    memory = psutil.virtual_memory()
    return {
        "cpu_percent": round(psutil.cpu_percent(interval=None), 1),
        "memory_percent": round(memory.percent, 1),
        "memory_used_gb": round(memory.used / (1024**3), 1),
        "memory_total_gb": round(memory.total / (1024**3), 1),
        "active_tools": len(tool_registry.get_active_schemas()),
        "authenticated_clients": len(manager.active_connections),
        "process_memory_mb": round(psutil.Process().memory_info().rss / (1024**2), 1),
        "provider": runtime_telemetry.snapshot(),
        **battery_snapshot(),
        **network_sampler.sample(),
    }
