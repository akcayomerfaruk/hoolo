"""Workspace snapshots and output redaction for controlled Codex writes."""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


class WorkspaceInspectionError(RuntimeError):
    pass


@dataclass(frozen=True)
class WorkspaceSnapshot:
    head: str
    file_hashes: dict[str, str]


_SECRET_PATTERNS = (
    re.compile(
        r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password)\b(\s*[:=]\s*)([^\s,;]+)"
    ),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\b(?:eyJ[A-Za-z0-9_-]+\.){2}[A-Za-z0-9_-]+\b"),
)


def redact_codex_output(value: str, *, limit: int = 12_000) -> str:
    cleaned = value
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub(r"\1\2[REDACTED]", cleaned) if pattern.groups >= 3 else pattern.sub("[REDACTED]", cleaned)
    if len(cleaned) > limit:
        return cleaned[:limit] + "\n[Çıktı Hoolo tarafından sınırlandı.]"
    return cleaned


def _git(root: Path, *args: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            check=True,
            capture_output=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise WorkspaceInspectionError("Codex yazma görevi için geçerli bir Git çalışma alanı gerekli.") from exc
    return result.stdout


def _changed_paths(root: Path) -> set[str]:
    tracked = _git(root, "diff", "--name-only", "-z", "HEAD", "--", ".").split(b"\0")
    untracked = _git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", ".").split(b"\0")
    return {
        item.decode("utf-8", errors="surrogateescape").replace("\\", "/") for item in (*tracked, *untracked) if item
    }


def capture_workspace_snapshot(root_value: str | Path) -> WorkspaceSnapshot:
    root = Path(root_value).resolve(strict=True)
    top_level = Path(_git(root, "rev-parse", "--show-toplevel").decode().strip()).resolve(strict=True)
    if top_level != root:
        raise WorkspaceInspectionError("Codex yazma görevi Git çalışma alanının kökünde başlatılmalıdır.")
    head = _git(root, "rev-parse", "HEAD").decode().strip()
    hashes: dict[str, str] = {}
    for relative in sorted(_changed_paths(root)):
        path = root / relative
        if not path.is_file():
            hashes[relative] = "<missing>"
            continue
        try:
            hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            hashes[relative] = "<unreadable>"
    return WorkspaceSnapshot(head=head, file_hashes=hashes)


def changed_by_task(before: WorkspaceSnapshot, after: WorkspaceSnapshot) -> list[str]:
    paths = set(before.file_hashes) | set(after.file_hashes)
    return sorted(path for path in paths if before.file_hashes.get(path) != after.file_hashes.get(path))
