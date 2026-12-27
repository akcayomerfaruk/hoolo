"""Security policy for Hoolo's optional Codex developer worker."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from config.settings import Settings
from core.messages import text


class CodexPolicyError(ValueError):
    """Raised when a Codex request is outside the explicitly allowed scope."""


@dataclass(frozen=True)
class CodexReadOnlyScope:
    working_directory: Path
    model: str


def configured_codex_roots(settings: Settings) -> tuple[Path, ...]:
    """Return canonical, existing directories from the explicit allowlist."""
    roots: list[Path] = []
    for raw_value in settings.codex_allowed_roots.split(os.pathsep):
        value = raw_value.strip()
        if not value:
            continue
        try:
            root = Path(value).expanduser().resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if root.is_dir() and root not in roots:
            roots.append(root)
    return tuple(roots)


def authorize_codex_readonly(settings: Settings, working_directory: str | Path) -> CodexReadOnlyScope:
    """Authorize a read-only Codex analysis inside one configured project root."""
    if not settings.codex_enabled:
        raise CodexPolicyError(
            text("Codex worker ayarlardan etkinleştirilmemiş.", "Codex is not turned on in the settings.")
        )

    roots = configured_codex_roots(settings)
    if not roots:
        raise CodexPolicyError(
            text("Codex için izin verilen bir proje kökü tanımlanmamış.", "No project folder is allowed for Codex.")
        )

    try:
        candidate = Path(working_directory).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise CodexPolicyError(
            text("Codex çalışma klasörü mevcut değil.", "The Codex project folder does not exist.")
        ) from exc
    if not candidate.is_dir():
        raise CodexPolicyError("Codex çalışma yolu bir klasör olmalı.")
    if not any(candidate == root or candidate.is_relative_to(root) for root in roots):
        raise CodexPolicyError(
            text(
                "Codex yalnızca açıkça izin verilen proje köklerinde çalışabilir.",
                "Codex may only work in the project folders you allowed.",
            )
        )

    model = settings.codex_model.strip()
    if not model:
        raise CodexPolicyError("Codex modeli boş olamaz.")
    return CodexReadOnlyScope(working_directory=candidate, model=model)
