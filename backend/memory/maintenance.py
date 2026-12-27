"""Backup, restore and complete removal of the user's data.

Restoring and erasing replace files that are in use, so they are only prepared
here and carried out by `apply_pending` at the next start.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import shutil
import sqlite3
import subprocess
import zipfile
from contextlib import closing
from pathlib import Path
from typing import Any

from core.messages import text
from core.secret_store import SecretStoreError, delete_secret
from core.windows_scheduler import remove_job
from memory.db import MIGRATIONS
from memory.recovery import create_verified_backup, verify_database

logger = logging.getLogger(__name__)

FORMAT_VERSION = 1
MAX_BACKUP_BYTES = 2 * 1024**3
_PENDING = "pending-restore"
_ERASE_MARK = "erase-on-start"
_SETTINGS = "settings.env"
_DATABASE = "hoolo.db"
# The program was called NOVA before; its backups can still be restored.
_DATABASE_IN_BACKUP = {"hoolo": _DATABASE, "nova": "nova.db"}
# Only these belong to Hoolo; anything else in the folder is left alone.
_OWN_FILES = (".env", "api_keys.json", "google_token.json", "gmail_token.json", "spotify_token.json")
_OWN_FOLDERS = ("backups", "recovery", "models", _PENDING)
_SECRETS = (
    "gemini-api-key",
    "spotify-client-secret",
    "spotify-oauth-token",
    "google-calendar-oauth-token",
    "gmail-oauth-token",
)


class MaintenanceError(ValueError):
    """The backup or restore could not be done; the text says why."""


def _public_settings(env_path: Path) -> str:
    """Settings without anything that looks like a secret."""
    if not env_path.is_file():
        return ""
    lines = env_path.read_text(encoding="utf-8").splitlines()
    private = ("KEY", "SECRET", "TOKEN", "PASSWORD")
    return "\n".join(line for line in lines if not any(word in line.partition("=")[0].upper() for word in private))


def export_backup(target: Path, db_path: Path, env_path: Path, app_version: str) -> Path:
    if target.suffix.casefold() != ".zip" or not target.parent.is_dir():
        raise MaintenanceError(text("Yedek bir .zip dosyası olarak kaydedilmeli.", "The backup must be a .zip file."))
    working = target.with_suffix(".tmp")
    snapshot = create_verified_backup(db_path, target.parent / f".hoolo-{dt.datetime.now():%H%M%S%f}", keep=1)
    manifest = {
        "app": "hoolo",
        "format": FORMAT_VERSION,
        "version": app_version,
        "created_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "schema": len(MIGRATIONS),
    }
    try:
        with zipfile.ZipFile(working, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, indent=2))
            archive.writestr(_SETTINGS, _public_settings(env_path))
            archive.write(snapshot, _DATABASE)
        working.replace(target)
    except OSError as exc:
        raise MaintenanceError(text("Yedek bu konuma yazılamadı.", "The backup could not be written there.")) from exc
    finally:
        working.unlink(missing_ok=True)
        shutil.rmtree(snapshot.parent, ignore_errors=True)
    return target


def prepare_restore(source: Path, data_dir: Path) -> dict[str, Any]:
    """Check a backup completely before anything of the current data is touched."""
    pending = data_dir / _PENDING
    shutil.rmtree(pending, ignore_errors=True)
    pending.mkdir(parents=True)
    try:
        with zipfile.ZipFile(source) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            packed_database = _DATABASE_IN_BACKUP.get(manifest.get("app"))
            if packed_database is None or not isinstance(manifest.get("schema"), int):
                raise MaintenanceError(text("Bu bir Hoolo yedeği değil.", "This is not a Hoolo backup."))
            if manifest["schema"] > len(MIGRATIONS) or manifest.get("format", 0) > FORMAT_VERSION:
                raise MaintenanceError(
                    text(
                        "Yedek daha yeni bir Hoolo sürümünden. Önce Hoolo'yu güncelle.",
                        "This backup needs a newer Hoolo.",
                    )
                )
            if archive.getinfo(packed_database).file_size > MAX_BACKUP_BYTES:
                raise MaintenanceError(text("Yedek çok büyük.", "The backup is too large."))
            for packed_name, name in ((packed_database, _DATABASE), (_SETTINGS, _SETTINGS)):
                with archive.open(packed_name) as packed, (pending / name).open("wb") as unpacked:
                    shutil.copyfileobj(packed, unpacked)
        healthy, detail = verify_database(pending / _DATABASE)
        if not healthy:
            logger.warning("Yedekteki veritabanı bozuk: %s", detail)
            raise MaintenanceError(text("Yedekteki veriler bozuk.", "The data in this backup is damaged."))
        with closing(sqlite3.connect(pending / _DATABASE)) as connection:
            conversations = connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    except (OSError, KeyError, ValueError, sqlite3.DatabaseError, zipfile.BadZipFile) as exc:
        shutil.rmtree(pending, ignore_errors=True)
        if isinstance(exc, MaintenanceError):
            raise
        raise MaintenanceError(text("Yedek dosyası okunamadı.", "The backup file could not be read.")) from exc
    (pending / "ready").touch()
    return {"created_at": manifest.get("created_at", ""), "conversations": conversations}


def prepare_erase(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / _ERASE_MARK).touch()


def apply_pending(data_dir: Path, db_path: Path, env_path: Path) -> str | None:
    """Run at start, before the database is opened. Returns what was done."""
    if (data_dir / _ERASE_MARK).exists():
        _erase(data_dir, db_path)
        return "erased"
    pending = data_dir / _PENDING
    if not (pending / "ready").exists():
        shutil.rmtree(pending, ignore_errors=True)
        return None
    if db_path.exists():
        create_verified_backup(db_path)  # The replaced data stays available in the backups folder.
    for suffix in ("-wal", "-shm"):
        Path(f"{db_path}{suffix}").unlink(missing_ok=True)
    (pending / _DATABASE).replace(db_path)
    restored = re.sub(r"(?m)^NOVA_", "HOOLO_", (pending / _SETTINGS).read_text(encoding="utf-8").strip())
    if restored:
        env_path.write_text(restored + "\n", encoding="utf-8")
    shutil.rmtree(pending, ignore_errors=True)
    return "restored"


def _remove_windows_tasks(db_path: Path) -> None:
    """Alarms and reminders also exist as Windows tasks that would keep starting Hoolo."""
    if not db_path.is_file():
        return
    try:
        with closing(sqlite3.connect(db_path)) as connection:
            waiting = connection.execute(
                "SELECT id FROM scheduled_jobs WHERE status = 'scheduled' AND kind IN ('alarm', 'reminder')"
            ).fetchall()
    except sqlite3.DatabaseError:
        logger.warning("Planlı işler okunamadığı için Windows görevleri silinemedi.")
        return
    for (job_id,) in waiting:
        try:
            remove_job(job_id)
        except (OSError, ValueError, subprocess.SubprocessError):
            logger.warning("Windows görevi silinemedi: %s", job_id)


def _erase(data_dir: Path, db_path: Path) -> None:
    _remove_windows_tasks(db_path)
    for name in _SECRETS:
        try:
            delete_secret(name)
        except SecretStoreError:
            logger.exception("Kayıtlı anahtar silinemedi: %s", name)
    for path in [Path(f"{db_path}{suffix}") for suffix in ("", "-wal", "-shm")] + [
        data_dir / name for name in _OWN_FILES
    ]:
        path.unlink(missing_ok=True)
    for name in _OWN_FOLDERS:
        shutil.rmtree(data_dir / name, ignore_errors=True)
    # Last, so an interrupted removal continues at the next start.
    (data_dir / _ERASE_MARK).unlink(missing_ok=True)


def storage_summary(data_dir: Path, db_path: Path) -> dict[str, int]:
    def size(path: Path) -> int:
        if path.is_file():
            return path.stat().st_size
        return sum(item.stat().st_size for item in path.rglob("*") if item.is_file()) if path.is_dir() else 0

    return {
        "database": sum(size(Path(f"{db_path}{suffix}")) for suffix in ("", "-wal", "-shm")),
        "backups": size(data_dir / "backups"),
        "models": size(data_dir / "models"),
    }
