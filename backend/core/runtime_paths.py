"""Development and packaged-runtime path boundaries."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def source_root() -> Path:
    return Path(__file__).resolve().parents[2]


def resource_root() -> Path:
    configured = os.getenv("HOOLO_RESOURCE_DIR", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    frozen_root = getattr(sys, "_MEIPASS", None)
    return Path(frozen_root) if frozen_root else source_root()


def data_root() -> Path:
    configured = os.getenv("HOOLO_DATA_DIR", "").strip()
    return Path(configured).expanduser().resolve() if configured else source_root() / "backend" / "config"


def log_root() -> Path:
    configured = os.getenv("HOOLO_LOG_DIR", "").strip()
    return Path(configured).expanduser().resolve() if configured else source_root() / "logs"
