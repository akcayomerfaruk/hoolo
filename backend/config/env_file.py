"""Atomic updates of the user's settings file without touching other lines."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path

_KEY = re.compile(r"HOOLO_[A-Z0-9_]+")
_NEEDS_QUOTES = re.compile(r"[\s#'\"]")


def _encode(value: str) -> str:
    if any(character in value for character in "\r\n\0"):
        raise ValueError("Ayar değeri satır sonu içeremez.")
    if not _NEEDS_QUOTES.search(value):
        return value
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


def update_env_file(path: Path, values: Mapping[str, str]) -> None:
    """Write the given keys, keep everything else, then mirror them in the process."""
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    for key, value in values.items():
        if not _KEY.fullmatch(key):
            raise ValueError(f"Geçersiz ayar anahtarı: {key}")
        line = f"{key}={_encode(value)}"
        pattern = re.compile(rf"(?m)^{re.escape(key)}=.*$")
        if pattern.search(text):
            text = pattern.sub(line.replace("\\", "\\\\"), text)
        else:
            text = f"{text}{'' if not text or text.endswith(chr(10)) else chr(10)}{line}\n"

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".env.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)
    os.environ.update(values)
