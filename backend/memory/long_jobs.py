"""Persistent state machine for observable long-running work."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from memory.db import get_db

JOB_STATUSES = {"queued", "running", "waiting_for_user", "paused", "completed", "failed", "cancelled"}
TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
STEP_STATUSES = {"queued", "running", "completed", "failed", "cancelled", "skipped"}
TERMINAL_STEP_STATUSES = {"completed", "failed", "cancelled", "skipped"}


def _now() -> datetime:
    return datetime.now(UTC)


def _utc_text(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Tarih saat dilimi içermelidir.")
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _json(value: Any, *, max_length: int) -> str:
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise ValueError("Görev metadata değeri JSON uyumlu olmalıdır.") from exc
    if len(encoded) > max_length:
        raise ValueError("Görev metadata değeri çok büyük.")
    return encoded


def _decode_json(value: str, fallback: Any) -> Any:
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback


def _clean_text(value: str, *, field: str, limit: int, required: bool = True) -> str:
    cleaned = " ".join(value.split()) if isinstance(value, str) else ""
    if required and not cleaned:
        raise ValueError(f"{field} gereklidir.")
    if len(cleaned) > limit:
        raise ValueError(f"{field} çok uzun.")
    return cleaned


def _record_event(
    conn: sqlite3.Connection,
    job_id: str,
    kind: str,
    message: str,
    *,
    data: dict[str, Any] | None = None,
    created_at: str,
) -> None:
    conn.execute(
        "INSERT INTO long_job_events(id, job_id, kind, message, data_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (str(uuid.uuid4()), job_id, kind[:60], message[:1000], _json(data or {}, max_length=8_000), created_at),
    )


def _decode_job(row: sqlite3.Row, *, include_details: bool = False) -> dict[str, Any]:
    item = dict(row)
    item["scope"] = _decode_json(item.pop("scope_json"), {})
    item["permissions"] = _decode_json(item.pop("permissions_json"), [])
    item["resource_budget"] = _decode_json(item.pop("resource_budget_json"), {})
    item["cancel_requested"] = bool(item["cancel_requested"])
    if include_details:
        item["steps"] = list_long_job_steps(item["id"])
        item["events"] = list_long_job_events(item["id"])
        item["progress"] = calculate_long_job_progress(item["id"])
    return item


def create_long_job(
    *,
    kind: str,
    title: str,
    objective: str,
    steps: list[dict[str, Any]],
    scope: dict[str, Any] | None = None,
    permissions: list[str] | None = None,
    working_directory: str = "",
    resource_budget: dict[str, Any] | None = None,
    job_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    kind = _clean_text(kind, field="Görev türü", limit=60)
    title = _clean_text(title, field="Görev başlığı", limit=200)
    objective = _clean_text(objective, field="Görev hedefi", limit=4_000)
    if not isinstance(steps, list) or len(steps) > 100:
        raise ValueError("Görev adımları liste olmalı ve en fazla 100 öğe içermelidir.")
    normalized_steps: list[tuple[str, bool]] = []
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError("Görev adımı nesne olmalıdır.")
        step_title = _clean_text(str(step.get("title", "")), field=f"{index + 1}. adım başlığı", limit=240)
        normalized_steps.append((step_title, bool(step.get("measurable", True))))
    scope = scope or {}
    permissions = permissions or []
    resource_budget = resource_budget or {}
    if not isinstance(scope, dict) or not isinstance(resource_budget, dict):
        raise ValueError("Görev kapsamı ve kaynak bütçesi nesne olmalıdır.")
    if not isinstance(permissions, list) or any(not isinstance(item, str) for item in permissions):
        raise ValueError("Görev izinleri metin listesi olmalıdır.")
    clean_permissions = list(dict.fromkeys(_clean_text(item, field="Görev izni", limit=80) for item in permissions))
    clean_workdir = working_directory.strip() if isinstance(working_directory, str) else ""
    if len(clean_workdir) > 1024:
        raise ValueError("Çalışma dizini çok uzun.")
    if clean_workdir:
        path = Path(clean_workdir).expanduser()
        if not path.is_absolute():
            raise ValueError("Çalışma dizini mutlak olmalıdır.")

    timestamp = _utc_text(now or _now())
    job_id = job_id or str(uuid.uuid4())
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            """
            INSERT INTO long_running_jobs(
                id, kind, title, objective, scope_json, permissions_json,
                working_directory, resource_budget_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                kind,
                title,
                objective,
                _json(scope, max_length=16_000),
                _json(clean_permissions, max_length=4_000),
                clean_workdir,
                _json(resource_budget, max_length=8_000),
                timestamp,
                timestamp,
            ),
        )
        for position, (step_title, measurable) in enumerate(normalized_steps, start=1):
            conn.execute(
                "INSERT INTO long_job_steps(id, job_id, position, title, measurable) VALUES (?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), job_id, position, step_title, int(measurable)),
            )
        _record_event(conn, job_id, "created", "Uzun görev kuyruğa alındı.", created_at=timestamp)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    result = get_long_job(job_id, include_details=True)
    if result is None:
        raise RuntimeError("Oluşturulan uzun görev okunamadı.")
    return result


def get_long_job(job_id: str, *, include_details: bool = False) -> dict[str, Any] | None:
    row = get_db().execute("SELECT * FROM long_running_jobs WHERE id = ?", (job_id,)).fetchone()
    return _decode_job(row, include_details=include_details) if row else None


def list_long_jobs(*, statuses: Iterable[str] | None = None, limit: int = 100) -> list[dict[str, Any]]:
    selected = list(dict.fromkeys(statuses or []))
    if any(status not in JOB_STATUSES for status in selected):
        raise ValueError("Bilinmeyen uzun görev durumu.")
    limit = max(1, min(int(limit), 200))
    conn = get_db()
    if selected:
        placeholders = ",".join("?" for _ in selected)
        rows = conn.execute(
            f"SELECT * FROM long_running_jobs WHERE status IN ({placeholders}) ORDER BY created_at DESC LIMIT ?",  # noqa: S608
            (*selected, limit),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM long_running_jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [_decode_job(row) for row in rows]


def list_long_job_steps(job_id: str) -> list[dict[str, Any]]:
    rows = get_db().execute("SELECT * FROM long_job_steps WHERE job_id = ? ORDER BY position", (job_id,)).fetchall()
    return [{**dict(row), "measurable": bool(row["measurable"])} for row in rows]


def list_long_job_events(job_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
    rows = (
        get_db()
        .execute(
            "SELECT * FROM long_job_events WHERE job_id = ? ORDER BY created_at, rowid LIMIT ?",
            (job_id, max(1, min(int(limit), 500))),
        )
        .fetchall()
    )
    events: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["data"] = _decode_json(item.pop("data_json"), {})
        events.append(item)
    return events


def calculate_long_job_progress(job_id: str) -> dict[str, Any]:
    steps = list_long_job_steps(job_id)
    if not steps:
        return {"measurable": False, "completed": 0, "total": 0, "percent": None}
    completed = sum(step["status"] in TERMINAL_STEP_STATUSES for step in steps)
    measurable = all(step["measurable"] for step in steps)
    return {
        "measurable": measurable,
        "completed": completed,
        "total": len(steps),
        "percent": round(completed * 100 / len(steps)) if measurable else None,
    }


def claim_next_long_job(
    worker_id: str,
    *,
    kinds: Iterable[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    worker_id = _clean_text(worker_id, field="Worker kimliği", limit=120)
    selected_kinds = list(dict.fromkeys(kinds or []))
    if any(not isinstance(kind, str) or not kind.strip() for kind in selected_kinds):
        raise ValueError("Görev türleri boş olmayan metinler olmalıdır.")
    timestamp = _utc_text(now or _now())
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if selected_kinds:
            placeholders = ",".join("?" for _ in selected_kinds)
            row = conn.execute(
                "SELECT id FROM long_running_jobs WHERE status = 'queued' AND cancel_requested = 0 "  # noqa: S608
                f"AND kind IN ({placeholders}) ORDER BY created_at LIMIT 1",
                tuple(selected_kinds),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id FROM long_running_jobs WHERE status = 'queued' AND cancel_requested = 0 "
                "ORDER BY created_at LIMIT 1"
            ).fetchone()
        if row is None:
            conn.commit()
            return None
        updated = conn.execute(
            """
            UPDATE long_running_jobs
            SET status = 'running', worker_id = ?, heartbeat_at = ?,
                started_at = COALESCE(started_at, ?), updated_at = ?
            WHERE id = ? AND status = 'queued' AND cancel_requested = 0
            """,
            (worker_id, timestamp, timestamp, timestamp, row["id"]),
        )
        if updated.rowcount != 1:
            conn.rollback()
            return None
        _record_event(
            conn,
            row["id"],
            "claimed",
            "Görev worker tarafından alındı.",
            data={"worker_id": worker_id},
            created_at=timestamp,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_long_job(row["id"], include_details=True)


def heartbeat_long_job(job_id: str, worker_id: str, *, now: datetime | None = None) -> bool:
    timestamp = _utc_text(now or _now())
    conn = get_db()
    result = conn.execute(
        "UPDATE long_running_jobs SET heartbeat_at = ?, updated_at = ? "
        "WHERE id = ? AND status = 'running' AND worker_id = ?",
        (timestamp, timestamp, job_id, worker_id),
    )
    conn.commit()
    return result.rowcount == 1


def long_job_cancel_requested(job_id: str, worker_id: str) -> bool:
    row = (
        get_db()
        .execute(
            "SELECT cancel_requested FROM long_running_jobs WHERE id = ? AND status = 'running' AND worker_id = ?",
            (job_id, worker_id),
        )
        .fetchone()
    )
    return bool(row and row["cancel_requested"])


def append_long_job_event(
    job_id: str,
    worker_id: str,
    kind: str,
    message: str,
    *,
    data: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> bool:
    clean_kind = _clean_text(kind, field="Olay türü", limit=60)
    clean_message = _clean_text(message, field="Olay mesajı", limit=1_000)
    timestamp = _utc_text(now or _now())
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        owner = conn.execute(
            "SELECT 1 FROM long_running_jobs WHERE id = ? AND status = 'running' AND worker_id = ?",
            (job_id, worker_id),
        ).fetchone()
        if owner is None:
            conn.rollback()
            return False
        _record_event(
            conn,
            job_id,
            clean_kind,
            clean_message,
            data=data,
            created_at=timestamp,
        )
        conn.execute("UPDATE long_running_jobs SET updated_at = ? WHERE id = ?", (timestamp, job_id))
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise


def release_long_job(job_id: str, worker_id: str, message: str, *, now: datetime | None = None) -> bool:
    """Return an owned running job to the queue during graceful worker shutdown."""
    clean_message = _clean_text(message, field="Bırakma mesajı", limit=1_000)
    timestamp = _utc_text(now or _now())
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        result = conn.execute(
            """
            UPDATE long_running_jobs
            SET status = CASE WHEN cancel_requested = 1 THEN 'cancelled' ELSE 'queued' END,
                worker_id = NULL, heartbeat_at = NULL, updated_at = ?,
                finished_at = CASE WHEN cancel_requested = 1 THEN ? ELSE NULL END
            WHERE id = ? AND status = 'running' AND worker_id = ?
            """,
            (timestamp, timestamp, job_id, worker_id),
        )
        if result.rowcount != 1:
            conn.rollback()
            return False
        conn.execute(
            """
            UPDATE long_job_steps
            SET status = CASE
                    WHEN (SELECT cancel_requested FROM long_running_jobs WHERE id = ?) = 1 THEN 'cancelled'
                    ELSE 'queued'
                END,
                started_at = CASE
                    WHEN (SELECT cancel_requested FROM long_running_jobs WHERE id = ?) = 1 THEN started_at
                    ELSE NULL
                END,
                finished_at = CASE
                    WHEN (SELECT cancel_requested FROM long_running_jobs WHERE id = ?) = 1 THEN ?
                    ELSE NULL
                END
            WHERE job_id = ? AND status = 'running'
            """,
            (job_id, job_id, job_id, timestamp, job_id),
        )
        _record_event(conn, job_id, "released", clean_message, created_at=timestamp)
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise


def recover_stale_long_jobs(*, stale_after: timedelta = timedelta(minutes=2), now: datetime | None = None) -> int:
    now_value = now or _now()
    threshold = _utc_text(now_value - stale_after)
    timestamp = _utc_text(now_value)
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        rows = conn.execute(
            "SELECT id, worker_id FROM long_running_jobs "
            "WHERE status = 'running' AND (heartbeat_at IS NULL OR heartbeat_at < ?)",
            (threshold,),
        ).fetchall()
        for row in rows:
            conn.execute(
                """
                UPDATE long_running_jobs
                SET status = CASE WHEN cancel_requested = 1 THEN 'cancelled' ELSE 'queued' END,
                    worker_id = NULL, heartbeat_at = NULL, updated_at = ?,
                    finished_at = CASE WHEN cancel_requested = 1 THEN ? ELSE NULL END,
                    last_error = CASE WHEN cancel_requested = 1 THEN ''
                                 ELSE 'Çalışma yarıda kesildi; görev yeniden sıraya alındı.' END
                WHERE id = ? AND status = 'running'
                """,
                (timestamp, timestamp, row["id"]),
            )
            _record_event(
                conn,
                row["id"],
                "worker_lost",
                "Worker heartbeat kesildi; görev güvenli recovery işlemine alındı.",
                data={"previous_worker_id": row["worker_id"]},
                created_at=timestamp,
            )
        conn.commit()
        return len(rows)
    except Exception:
        conn.rollback()
        raise


def update_long_job_step(
    job_id: str,
    step_id: str,
    worker_id: str,
    *,
    status: str,
    summary: str = "",
    now: datetime | None = None,
) -> dict[str, Any] | None:
    if status not in STEP_STATUSES - {"queued"}:
        raise ValueError("Geçersiz adım durumu.")
    timestamp = _utc_text(now or _now())
    summary = summary[:2_000]
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        owner = conn.execute(
            "SELECT 1 FROM long_running_jobs WHERE id = ? AND status = 'running' AND worker_id = ?",
            (job_id, worker_id),
        ).fetchone()
        if owner is None:
            conn.rollback()
            return None
        started_at = timestamp if status == "running" else None
        finished_at = timestamp if status in TERMINAL_STEP_STATUSES else None
        result = conn.execute(
            """
            UPDATE long_job_steps
            SET status = ?, summary = ?, started_at = COALESCE(started_at, ?), finished_at = ?
            WHERE id = ? AND job_id = ? AND status NOT IN ('completed', 'failed', 'cancelled', 'skipped')
            """,
            (status, summary, started_at, finished_at, step_id, job_id),
        )
        if result.rowcount != 1:
            conn.rollback()
            return None
        conn.execute("UPDATE long_running_jobs SET updated_at = ? WHERE id = ?", (timestamp, job_id))
        _record_event(
            conn,
            job_id,
            "step_updated",
            f"Görev adımı {status} durumuna geçti.",
            data={"step_id": step_id, "status": status},
            created_at=timestamp,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_long_job(job_id, include_details=True)


def ask_long_job_question(
    job_id: str,
    worker_id: str,
    question: str,
    *,
    question_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    question = _clean_text(question, field="Görev sorusu", limit=2_000)
    question_id = question_id or str(uuid.uuid4())
    timestamp = _utc_text(now or _now())
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        result = conn.execute(
            """
            UPDATE long_running_jobs
            SET status = 'waiting_for_user', worker_id = NULL, heartbeat_at = NULL,
                pending_question_id = ?, pending_question = ?, updated_at = ?
            WHERE id = ? AND status = 'running' AND worker_id = ?
            """,
            (question_id, question, timestamp, job_id, worker_id),
        )
        if result.rowcount != 1:
            conn.rollback()
            return None
        _record_event(conn, job_id, "question", question, data={"question_id": question_id}, created_at=timestamp)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_long_job(job_id, include_details=True)


def answer_long_job_question(
    job_id: str,
    question_id: str,
    answer: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    answer = _clean_text(answer, field="Görev cevabı", limit=4_000)
    timestamp = _utc_text(now or _now())
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        result = conn.execute(
            """
            UPDATE long_running_jobs
            SET status = 'queued', pending_question_id = NULL, pending_question = '', updated_at = ?
            WHERE id = ? AND status = 'waiting_for_user' AND pending_question_id = ?
            """,
            (timestamp, job_id, question_id),
        )
        if result.rowcount != 1:
            conn.rollback()
            return None
        _record_event(
            conn,
            job_id,
            "answer",
            "Kullanıcı görev sorusunu yanıtladı.",
            data={"question_id": question_id, "answer": answer},
            created_at=timestamp,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_long_job(job_id, include_details=True)


def request_long_job_cancel(job_id: str, *, now: datetime | None = None) -> dict[str, Any] | None:
    timestamp = _utc_text(now or _now())
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT status FROM long_running_jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None or row["status"] in TERMINAL_STATUSES:
            conn.rollback()
            return None
        if row["status"] == "running":
            conn.execute(
                "UPDATE long_running_jobs SET cancel_requested = 1, updated_at = ? WHERE id = ?", (timestamp, job_id)
            )
            message = "Çalışan göreve iptal sinyali gönderildi; dış çağrı hemen durmayabilir."
        else:
            conn.execute(
                """
                UPDATE long_running_jobs
                SET status = 'cancelled', cancel_requested = 1, pending_question_id = NULL,
                    pending_question = '', updated_at = ?, finished_at = ?
                WHERE id = ?
                """,
                (timestamp, timestamp, job_id),
            )
            conn.execute(
                "UPDATE long_job_steps SET status = 'cancelled', finished_at = ? "
                "WHERE job_id = ? AND status IN ('queued', 'running')",
                (timestamp, job_id),
            )
            message = "Görev iptal edildi."
        _record_event(conn, job_id, "cancel_requested", message, created_at=timestamp)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_long_job(job_id, include_details=True)


def finish_long_job(
    job_id: str,
    worker_id: str,
    *,
    outcome: str,
    summary: str = "",
    now: datetime | None = None,
) -> dict[str, Any] | None:
    if outcome not in TERMINAL_STATUSES:
        raise ValueError("Geçersiz görev sonucu.")
    timestamp = _utc_text(now or _now())
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT cancel_requested FROM long_running_jobs WHERE id = ? AND status = 'running' AND worker_id = ?",
            (job_id, worker_id),
        ).fetchone()
        if row is None:
            conn.rollback()
            return None
        final_outcome = "cancelled" if row["cancel_requested"] else outcome
        if final_outcome == "completed":
            unfinished = conn.execute(
                """
                SELECT 1 FROM long_job_steps
                WHERE job_id = ? AND status NOT IN ('completed', 'skipped')
                LIMIT 1
                """,
                (job_id,),
            ).fetchone()
            if unfinished is not None:
                conn.rollback()
                return None
        conn.execute(
            """
            UPDATE long_running_jobs
            SET status = ?, worker_id = NULL, heartbeat_at = NULL, output_summary = ?,
                last_error = ?, updated_at = ?, finished_at = ?
            WHERE id = ? AND status = 'running'
            """,
            (
                final_outcome,
                summary[:4_000] if final_outcome != "failed" else "",
                summary[:2_000] if final_outcome == "failed" else "",
                timestamp,
                timestamp,
                job_id,
            ),
        )
        if final_outcome == "cancelled":
            conn.execute(
                "UPDATE long_job_steps SET status = 'cancelled', finished_at = ? "
                "WHERE job_id = ? AND status IN ('queued', 'running')",
                (timestamp, job_id),
            )
        _record_event(conn, job_id, final_outcome, f"Görev {final_outcome} durumuyla sonlandı.", created_at=timestamp)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_long_job(job_id, include_details=True)
