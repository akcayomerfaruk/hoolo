"""Windows Task Scheduler adapter for waking or starting Hoolo at job time."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

from core.runtime_paths import resource_root

_SAFE_JOB_ID = re.compile(r"^[a-f0-9-]{36}$", re.IGNORECASE)
_PROJECT_ROOT = resource_root()
_TASK_SCRIPT = _PROJECT_ROOT / "scripts" / "scheduled_task.ps1"
_BOOTSTRAP_SCRIPT = _PROJECT_ROOT / "scripts" / "run_scheduled_job.ps1"


def _launcher_path() -> Path:
    configured = os.getenv("HOOLO_APP_EXECUTABLE", "").strip()
    return Path(configured) if configured else _PROJECT_ROOT / "start-hoolo.bat"


def _validate_job_id(job_id: str) -> str:
    if not isinstance(job_id, str) or not _SAFE_JOB_ID.fullmatch(job_id):
        raise ValueError("Windows görev kimliği geçersiz.")
    return job_id


def _run(operation: str, job_id: str, run_at_utc: str = "") -> None:
    _validate_job_id(job_id)
    if os.name != "nt":
        raise OSError("Windows Task Scheduler yalnızca Windows üzerinde kullanılabilir.")
    command = [
        "powershell.exe",
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(_TASK_SCRIPT),
        "-Operation",
        operation,
        "-JobId",
        job_id,
    ]
    if operation == "upsert":
        command.extend(
            [
                "-RunAtUtc",
                run_at_utc,
                "-BootstrapPath",
                str(_BOOTSTRAP_SCRIPT),
                "-LauncherPath",
                str(_launcher_path()),
            ]
        )
    result = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "Bilinmeyen Windows Task Scheduler hatası").strip()
        raise OSError(detail[:500])


def sync_job(job: dict[str, Any]) -> None:
    if job.get("status") != "scheduled":
        raise ValueError("Yalnızca planlanmış iş Windows'a kaydedilebilir.")
    _run("upsert", str(job.get("id", "")), str(job.get("run_at_utc", "")))


def remove_job(job_id: str) -> None:
    _run("delete", job_id)
