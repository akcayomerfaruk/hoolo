"""Persistent scheduled-job storage and atomic lifecycle transitions."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core.messages import text
from memory.db import get_db

JOB_STATUSES = {"scheduled", "running", "completed", "failed", "cancelled"}


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _utc_text(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Tarih saat dilimi içermelidir.")
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_run_at(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Çalışma zamanı gereklidir.")
    normalized = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(
            text("Çalışma zamanı geçerli ISO-8601 biçiminde olmalıdır.", "The time is not valid.")
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Çalışma zamanı saat dilimi içermelidir.")
    return parsed.astimezone(UTC)


def validate_timezone(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 100:
        raise ValueError("Geçerli bir saat dilimi gereklidir.")
    try:
        ZoneInfo(value.strip())
    except ZoneInfoNotFoundError as exc:
        # Windows does not ship the IANA database used by zoneinfo. Hoolo's
        # current single-computer scope only needs UTC and its configured
        # Europe/Istanbul zone; the original name is retained beside UTC.
        if value.strip() not in {"UTC", "Europe/Istanbul"}:
            raise ValueError("Saat dilimi tanınmıyor.") from exc
    return value.strip()


def _as_aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Çalışma zamanı saat dilimi içermelidir.")
    return value.astimezone(UTC)


def _decode_job(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    try:
        item["payload"] = json.loads(item.pop("payload_json"))
    except (TypeError, json.JSONDecodeError):
        item["payload"] = {}
    return item


def create_job(
    *,
    kind: str,
    title: str,
    payload: dict[str, Any],
    run_at: str | datetime,
    timezone_name: str,
    job_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    kind = kind.strip() if isinstance(kind, str) else ""
    title = title.strip() if isinstance(title, str) else ""
    if not kind or len(kind) > 60:
        raise ValueError("İş türü geçersiz.")
    if not title or len(title) > 200:
        raise ValueError(text("İş başlığı geçersiz.", "The title is not valid."))
    if not isinstance(payload, dict):
        raise ValueError("İş payload değeri nesne olmalıdır.")
    timezone_name = validate_timezone(timezone_name)
    run_at_value = parse_run_at(run_at) if isinstance(run_at, str) else _as_aware_utc(run_at)
    now_value = now or _utc_now()
    if run_at_value <= now_value.astimezone(UTC):
        raise ValueError(text("Çalışma zamanı gelecekte olmalıdır.", "The time must be in the future."))
    try:
        payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise ValueError("İş payload değeri JSON uyumlu olmalıdır.") from exc
    if len(payload_json) > 16_000:
        raise ValueError("İş payload değeri çok büyük.")

    created_at = _utc_text(now_value)
    job_id = job_id or str(uuid.uuid4())
    conn = get_db()
    conn.execute(
        """
        INSERT INTO scheduled_jobs(
            id, kind, title, payload_json, run_at_utc, timezone,
            status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'scheduled', ?, ?)
        """,
        (job_id, kind, title, payload_json, _utc_text(run_at_value), timezone_name, created_at, created_at),
    )
    conn.commit()
    job = get_job(job_id)
    if job is None:
        raise RuntimeError("Oluşturulan iş okunamadı.")
    return job


def get_job(job_id: str) -> dict[str, Any] | None:
    row = get_db().execute("SELECT * FROM scheduled_jobs WHERE id = ?", (job_id,)).fetchone()
    return _decode_job(row) if row else None


def list_jobs(*, statuses: Iterable[str] | None = None, limit: int = 100) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 200))
    selected = list(dict.fromkeys(statuses or []))
    if any(status not in JOB_STATUSES for status in selected):
        raise ValueError("Bilinmeyen iş durumu.")
    conn = get_db()
    if selected:
        placeholders = ",".join("?" for _ in selected)
        rows = conn.execute(
            f"SELECT * FROM scheduled_jobs WHERE status IN ({placeholders}) ORDER BY run_at_utc, created_at LIMIT ?",  # noqa: S608
            (*selected, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM scheduled_jobs ORDER BY run_at_utc, created_at LIMIT ?",
            (limit,),
        ).fetchall()
    return [_decode_job(row) for row in rows]


def update_job(
    job_id: str,
    *,
    title: str | None = None,
    payload: dict[str, Any] | None = None,
    run_at: str | datetime | None = None,
    timezone_name: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    current = get_job(job_id)
    if current is None:
        return None
    if current["status"] != "scheduled":
        raise ValueError(text("Yalnızca planlanmış işler güncellenebilir.", "Only planned items can be changed."))
    next_title = current["title"] if title is None else title.strip()
    if not next_title or len(next_title) > 200:
        raise ValueError(text("İş başlığı geçersiz.", "The title is not valid."))
    next_payload = current["payload"] if payload is None else payload
    if not isinstance(next_payload, dict):
        raise ValueError("İş payload değeri nesne olmalıdır.")
    try:
        payload_json = json.dumps(next_payload, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise ValueError("İş payload değeri JSON uyumlu olmalıdır.") from exc
    if len(payload_json) > 16_000:
        raise ValueError("İş payload değeri çok büyük.")
    next_timezone = current["timezone"] if timezone_name is None else validate_timezone(timezone_name)
    next_run_at = (
        parse_run_at(current["run_at_utc"] if run_at is None else run_at)
        if isinstance(run_at, str) or run_at is None
        else _as_aware_utc(run_at)
    )
    now_value = now or _utc_now()
    if next_run_at <= now_value.astimezone(UTC):
        raise ValueError(text("Çalışma zamanı gelecekte olmalıdır.", "The time must be in the future."))
    conn = get_db()
    result = conn.execute(
        """
        UPDATE scheduled_jobs
        SET title = ?, payload_json = ?, run_at_utc = ?, timezone = ?, updated_at = ?, last_error = ''
        WHERE id = ? AND status = 'scheduled'
        """,
        (next_title, payload_json, _utc_text(next_run_at), next_timezone, _utc_text(now_value), job_id),
    )
    conn.commit()
    if result.rowcount != 1:
        return None
    return get_job(job_id)


def restore_scheduled_job(snapshot: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """Restore a previously read scheduled job after an external sync failure.

    This deliberately bypasses the future-time validation used by user-facing
    updates: a Windows Task Scheduler call may take long enough for the old
    timestamp to pass while we are rolling back. The snapshot can only replace
    the same still-scheduled row.
    """
    if snapshot.get("status") != "scheduled":
        raise ValueError("Yalnızca planlanmış iş anlık görüntüsü geri alınabilir.")
    payload = snapshot.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("İş anlık görüntüsü geçersiz.")
    payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    conn = get_db()
    result = conn.execute(
        """
        UPDATE scheduled_jobs
        SET title = ?, payload_json = ?, run_at_utc = ?, timezone = ?,
            updated_at = ?, last_error = ''
        WHERE id = ? AND status = 'scheduled'
        """,
        (
            snapshot["title"],
            payload_json,
            snapshot["run_at_utc"],
            snapshot["timezone"],
            _utc_text(now or _utc_now()),
            snapshot["id"],
        ),
    )
    conn.commit()
    if result.rowcount != 1:
        raise RuntimeError("Planlanmış iş geri alınamadı.")
    restored = get_job(str(snapshot["id"]))
    if restored is None:
        raise RuntimeError("Geri alınan iş okunamadı.")
    return restored


def cancel_job(job_id: str, *, now: datetime | None = None) -> dict[str, Any] | None:
    now_text = _utc_text(now or _utc_now())
    conn = get_db()
    result = conn.execute(
        """
        UPDATE scheduled_jobs
        SET status = 'cancelled', updated_at = ?, completed_at = ?
        WHERE id = ? AND status = 'scheduled'
        """,
        (now_text, now_text, job_id),
    )
    conn.commit()
    if result.rowcount != 1:
        return None
    return get_job(job_id)


def claim_due_jobs(*, now: datetime | None = None, limit: int = 10) -> list[dict[str, Any]]:
    now_value = now or _utc_now()
    now_text = _utc_text(now_value)
    conn = get_db()
    claimed: list[dict[str, Any]] = []
    conn.execute("BEGIN IMMEDIATE")
    try:
        rows = conn.execute(
            """
            SELECT id FROM scheduled_jobs
            WHERE status = 'scheduled' AND run_at_utc <= ?
            ORDER BY run_at_utc, created_at
            LIMIT ?
            """,
            (now_text, max(1, min(limit, 50))),
        ).fetchall()
        for row in rows:
            job_id = row["id"]
            updated = conn.execute(
                """
                UPDATE scheduled_jobs
                SET status = 'running', claimed_at = ?, updated_at = ?, last_error = ''
                WHERE id = ? AND status = 'scheduled'
                """,
                (now_text, now_text, job_id),
            )
            if updated.rowcount != 1:
                continue
            run_id = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO job_runs(id, job_id, scheduled_for_utc, started_at)
                SELECT ?, id, run_at_utc, ? FROM scheduled_jobs WHERE id = ?
                """,
                (run_id, now_text, job_id),
            )
            job_row = conn.execute("SELECT * FROM scheduled_jobs WHERE id = ?", (job_id,)).fetchone()
            job = _decode_job(job_row)
            job["run_id"] = run_id
            claimed.append(job)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return claimed


def finish_job_run(
    job_id: str,
    run_id: str,
    *,
    outcome: str,
    result_summary: str = "",
    now: datetime | None = None,
) -> dict[str, Any] | None:
    if outcome not in {"completed", "failed", "cancelled"}:
        raise ValueError("Geçersiz iş sonucu.")
    now_text = _utc_text(now or _utc_now())
    status = outcome
    error = result_summary[:1000] if outcome == "failed" else ""
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        run_update = conn.execute(
            """
            UPDATE job_runs SET outcome = ?, result_summary = ?, finished_at = ?
            WHERE id = ? AND job_id = ? AND outcome = 'running'
            """,
            (outcome, result_summary[:2000], now_text, run_id, job_id),
        )
        if run_update.rowcount != 1:
            conn.rollback()
            return None
        conn.execute(
            """
            UPDATE scheduled_jobs
            SET status = ?, updated_at = ?, completed_at = ?, last_error = ?
            WHERE id = ? AND status = 'running'
            """,
            (status, now_text, now_text, error, job_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_job(job_id)


def recover_interrupted_jobs(*, now: datetime | None = None) -> int:
    now_text = _utc_text(now or _utc_now())
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        running_ids = [
            row["id"] for row in conn.execute("SELECT id FROM scheduled_jobs WHERE status = 'running'").fetchall()
        ]
        if not running_ids:
            conn.commit()
            return 0
        placeholders = ",".join("?" for _ in running_ids)
        conn.execute(
            f"""
            UPDATE job_runs
            SET outcome = 'interrupted', result_summary = 'Hoolo beklenmedik biçimde kapandı.', finished_at = ?
            WHERE job_id IN ({placeholders}) AND outcome = 'running'
            """,  # noqa: S608
            (now_text, *running_ids),
        )
        conn.execute(
            f"""
            UPDATE scheduled_jobs
            SET status = 'scheduled', claimed_at = NULL, updated_at = ?,
                last_error = 'Önceki çalışma yarıda kaldı; yeniden planlandı.'
            WHERE id IN ({placeholders}) AND status = 'running'
            """,  # noqa: S608
            (now_text, *running_ids),
        )
        conn.commit()
        return len(running_ids)
    except Exception:
        conn.rollback()
        raise
