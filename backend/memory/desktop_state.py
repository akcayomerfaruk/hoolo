"""Remembers window layouts and how to undo file changes."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from core.messages import text
from memory.db import get_db

KEPT_OPERATIONS = 50


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def save_layout(name: str, windows: list[dict[str, Any]]) -> None:
    clean = " ".join(name.split())[:80]
    if not clean:
        raise ValueError(text("Düzen adı gerekli.", "The layout needs a name."))
    db = get_db()
    db.execute(
        "INSERT INTO window_layouts(name, windows_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(name) DO UPDATE SET windows_json = excluded.windows_json, updated_at = excluded.updated_at",
        (clean, json.dumps(windows, ensure_ascii=False), _now()),
    )
    db.commit()


def list_layouts() -> list[dict[str, Any]]:
    rows = get_db().execute("SELECT * FROM window_layouts ORDER BY name")
    return [
        {"name": row["name"], "windows": len(json.loads(row["windows_json"])), "updated_at": row["updated_at"]}
        for row in rows
    ]


def get_layout(name: str) -> list[dict[str, Any]] | None:
    row = (
        get_db()
        .execute("SELECT windows_json FROM window_layouts WHERE name = ? COLLATE NOCASE", (name.strip(),))
        .fetchone()
    )
    return list(json.loads(row["windows_json"])) if row else None


def delete_layout(name: str) -> bool:
    db = get_db()
    cursor = db.execute("DELETE FROM window_layouts WHERE name = ? COLLATE NOCASE", (name.strip(),))
    db.commit()
    return cursor.rowcount > 0


def start_file_operation(kind: str, title: str) -> int:
    db = get_db()
    cursor = db.execute(
        "INSERT INTO file_operations(kind, title, created_at) VALUES (?, ?, ?)", (kind, title[:200], _now())
    )
    operation_id = int(cursor.lastrowid or 0)
    db.execute("DELETE FROM file_operations WHERE id <= ?", (operation_id - KEPT_OPERATIONS,))
    db.commit()
    return operation_id


def record_move(operation_id: int, source: str, target: str) -> None:
    db = get_db()
    db.execute("INSERT INTO file_moves(operation_id, source, target) VALUES (?, ?, ?)", (operation_id, source, target))
    db.commit()


def list_file_operations(limit: int = 20) -> list[dict[str, Any]]:
    rows = get_db().execute(
        """
        SELECT o.id, o.kind, o.title, o.created_at, o.undone_at, COUNT(m.id) AS files
        FROM file_operations o JOIN file_moves m ON m.operation_id = o.id
        GROUP BY o.id ORDER BY o.id DESC LIMIT ?
        """,
        (max(1, min(limit, KEPT_OPERATIONS)),),
    )
    return [dict(row) for row in rows]


def file_moves(operation_id: int | None = None) -> tuple[int, list[tuple[str, str]]] | None:
    """The moves of one operation, or of the newest one that was not undone yet."""
    db = get_db()
    row = db.execute(
        "SELECT id FROM file_operations WHERE undone_at IS NULL AND (? IS NULL OR id = ?) "
        "AND EXISTS (SELECT 1 FROM file_moves WHERE operation_id = file_operations.id) ORDER BY id DESC LIMIT 1",
        (operation_id, operation_id),
    ).fetchone()
    if row is None:
        return None
    moves = db.execute("SELECT source, target FROM file_moves WHERE operation_id = ? ORDER BY id", (row["id"],))
    return int(row["id"]), [(item["source"], item["target"]) for item in moves]


def mark_undone(operation_id: int) -> None:
    db = get_db()
    db.execute("UPDATE file_operations SET undone_at = ? WHERE id = ?", (_now(), operation_id))
    db.commit()
