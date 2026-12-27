"""Notes and to-dos, stored only on this computer."""

from __future__ import annotations

import datetime as dt
import sqlite3
from typing import Any, Literal

from core.folding import fold
from core.messages import text
from memory.db import get_db

NoteKind = Literal["note", "todo"]
# A long meeting, written down, is about this long.
MAX_CONTENT = 200_000


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def _public(row: sqlite3.Row) -> dict[str, Any]:
    return {**dict(row), "done": bool(row["done"]), "pinned": bool(row["pinned"])}


def _clean(title: str, content: str) -> tuple[str, str]:
    title, content = title.strip()[:200], content.strip()
    if len(content) > MAX_CONTENT:
        raise ValueError(text("Not çok uzun.", "The note is too long."))
    if not title:
        title = content.splitlines()[0][:80] if content else ""
    if not title:
        raise ValueError(text("Not boş olamaz.", "The note cannot be empty."))
    return title, content


def _due_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(text("Tarih 2026-08-09 biçiminde olmalı.", "The date must look like 2026-08-09.")) from exc


def create_note(
    title: str, content: str = "", *, kind: NoteKind = "note", due_on: str | None = None, pinned: bool = False
) -> dict[str, Any]:
    clean_title, clean_content = _clean(title, content)
    db = get_db()
    cursor = db.execute(
        "INSERT INTO notes(kind, title, content, due_on, pinned, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (kind, clean_title, clean_content, _due_date(due_on), int(pinned), _now(), _now()),
    )
    db.commit()
    return get_note(int(cursor.lastrowid or 0)) or {}


def get_note(note_id: int) -> dict[str, Any] | None:
    row = get_db().execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    return _public(row) if row else None


def list_notes(*, kind: NoteKind | None = None, query: str = "", include_done: bool = True) -> list[dict[str, Any]]:
    """Open items first, then by due date, then the newest."""
    rows = get_db().execute(
        """
        SELECT * FROM notes
        WHERE (? IS NULL OR kind = ?) AND (? OR done = 0)
        ORDER BY done, pinned DESC, due_on IS NULL, due_on, updated_at DESC
        """,
        (kind, kind, int(include_done)),
    )
    words = fold(query).split()
    notes = [_public(row) for row in rows]
    return [item for item in notes if all(word in fold(f"{item['title']} {item['content']}") for word in words)]


def update_note(
    note_id: int,
    *,
    title: str | None = None,
    content: str | None = None,
    done: bool | None = None,
    pinned: bool | None = None,
    due_on: str | None = None,
) -> dict[str, Any] | None:
    """Change only the given fields; an empty `due_on` removes the date."""
    current = get_note(note_id)
    if current is None:
        return None
    clean_title, clean_content = _clean(
        current["title"] if title is None else title, current["content"] if content is None else content
    )
    db = get_db()
    db.execute(
        "UPDATE notes SET title = ?, content = ?, done = ?, pinned = ?, due_on = ?, updated_at = ? WHERE id = ?",
        (
            clean_title,
            clean_content,
            int(current["done"] if done is None else done),
            int(current["pinned"] if pinned is None else pinned),
            current["due_on"] if due_on is None else _due_date(due_on),
            _now(),
            note_id,
        ),
    )
    db.commit()
    return get_note(note_id)


def delete_note(note_id: int) -> bool:
    db = get_db()
    cursor = db.execute("DELETE FROM notes WHERE id = ?", (note_id,))
    db.commit()
    return cursor.rowcount > 0


def due_todos(today: dt.date | None = None) -> list[dict[str, Any]]:
    """Open to-dos for today: overdue, due today, or without a date."""
    limit = (today or dt.date.today()).isoformat()
    return [item for item in list_notes(kind="todo", include_done=False) if (item["due_on"] or limit) <= limit]
