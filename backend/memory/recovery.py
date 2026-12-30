"""SQLite health checks, verified backups, and startup recovery."""

from __future__ import annotations

import shutil
import sqlite3
from contextlib import closing, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from core.messages import text


class DatabaseRecoveryError(RuntimeError):
    """Raised when the active database is corrupt and no valid backup exists."""


@dataclass(frozen=True)
class RecoveryReport:
    restored_from: Path | None = None
    quarantined_to: Path | None = None


def _timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")


def verify_database(path: Path) -> tuple[bool, str]:
    """Run SQLite quick_check without creating a missing database."""
    if not path.exists():
        return True, "new"

    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as connection:
            row = connection.execute("PRAGMA quick_check;").fetchone()
    except (OSError, sqlite3.DatabaseError) as exc:
        return False, str(exc)

    result = str(row[0]) if row else "quick_check returned no result"
    return result.lower() == "ok", result


def _valid_backups(backup_dir: Path) -> list[Path]:
    candidates = sorted(backup_dir.glob("hoolo-*.db"), reverse=True)
    return [candidate for candidate in candidates if verify_database(candidate)[0]]


def prepare_database(path: Path, backup_dir: Path | None = None) -> RecoveryReport:
    """Verify the active DB and restore the latest verified backup if required."""
    healthy, detail = verify_database(path)
    if healthy:
        return RecoveryReport()

    backups = _valid_backups(backup_dir or path.parent / "backups")
    if not backups:
        raise DatabaseRecoveryError(
            "Hoolo veritabanı bozuk görünüyor ve doğrulanmış bir yedek bulunamadı. "
            f"Orijinal dosya korunuyor: {path}. SQLite: {detail}"
        )

    quarantine_dir = path.parent / "recovery" / _timestamp()
    quarantine_dir.mkdir(parents=True, exist_ok=False)
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{path}{suffix}")
        if candidate.exists():
            candidate.replace(quarantine_dir / candidate.name)

    restored = path.with_suffix(path.suffix + ".restore-tmp")
    try:
        shutil.copy2(backups[0], restored)
        restored.replace(path)
        healthy, restore_detail = verify_database(path)
        if not healthy:
            raise DatabaseRecoveryError(
                f"Doğrulanmış yedek geri yüklendi ancak sağlık kontrolü başarısız: {restore_detail}"
            )
    finally:
        restored.unlink(missing_ok=True)

    return RecoveryReport(restored_from=backups[0], quarantined_to=quarantine_dir)


def create_verified_backup(path: Path, backup_dir: Path | None = None, keep: int = 7) -> Path:
    """Create a transactionally consistent SQLite backup and retain recent copies."""
    if keep < 1:
        raise ValueError("keep must be at least 1")

    destination_dir = backup_dir or path.parent / "backups"
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f"hoolo-{_timestamp()}.db"
    temporary = destination.with_suffix(".tmp")
    for unfinished in destination_dir.glob("hoolo-*.tmp"):  # Hoolo was closed by force during a backup.
        with suppress(OSError):
            unfinished.unlink()

    try:
        with closing(sqlite3.connect(path, timeout=10)) as source, closing(sqlite3.connect(temporary)) as target:
            source.backup(target)
        healthy, detail = verify_database(temporary)
        if not healthy:
            raise DatabaseRecoveryError(
                text(
                    f"Yeni veritabanı yedeği doğrulanamadı: {detail}", f"The new backup could not be verified: {detail}"
                )
            )
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)

    for stale in sorted(destination_dir.glob("hoolo-*.db"), reverse=True)[keep:]:
        stale.unlink(missing_ok=True)
    return destination
