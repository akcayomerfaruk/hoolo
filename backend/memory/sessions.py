"""
memory/sessions.py — Oturum ve mesaj yönetimi.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from core.messages import text
from memory.db import get_db


def create_session(provider_used: str = "") -> int:
    """Yeni oturum oluşturur ve oturum ID döner."""
    db = get_db()
    cursor = db.execute(
        "INSERT INTO sessions (provider_used) VALUES (?)",
        (provider_used,),
    )
    db.commit()
    return int(cursor.lastrowid or 0)


def end_session(session_id: int, summary: str = "") -> None:
    """Oturumu sonlandırır, bitiş zamanını, özetini ve mesaj sayısını günceller."""
    db = get_db()
    cursor = db.execute(
        "SELECT COUNT(*) as cnt FROM messages WHERE session_id = ?",
        (session_id,),
    )
    row = cursor.fetchone()
    count = row["cnt"] if row else 0

    if count == 0:
        db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        db.commit()
        return

    db.execute(
        """
        UPDATE sessions
        SET ended_at = CURRENT_TIMESTAMP, summary = ?, message_count = ?
        WHERE id = ?
        """,
        (summary, count, session_id),
    )
    db.commit()


def reopen_session(session_id: int) -> None:
    db = get_db()
    db.execute("UPDATE sessions SET ended_at = NULL WHERE id = ?", (session_id,))
    db.commit()


def recover_open_sessions() -> int:
    """Önceki beklenmeyen kapanışlardan açık kalan session'ları sonlandırır.

    Eski session'lar özetlenmez; mevcut mesaj sayıları hesaplanır ve boş özetle
    kapatılır. Böylece yarım kalmış konuşmalar yeni context'e yanlışlıkla girmez.
    """
    db = get_db()
    cursor = db.execute(
        """
        UPDATE sessions
        SET ended_at = CURRENT_TIMESTAMP,
            summary = COALESCE(summary, ''),
            message_count = (
                SELECT COUNT(*)
                FROM messages
                WHERE messages.session_id = sessions.id
            )
        WHERE ended_at IS NULL
        """
    )
    recovered = max(0, cursor.rowcount)
    # Remove legacy empty records as well as sessions that were empty on shutdown.
    db.execute(
        "DELETE FROM sessions WHERE ended_at IS NOT NULL AND (summary IS NULL OR summary = '') "
        "AND NOT EXISTS (SELECT 1 FROM messages WHERE messages.session_id = sessions.id)"
    )
    db.commit()
    return recovered


def add_message(
    session_id: int,
    role: str,
    content: str,
    tool_calls: list[Any] | None = None,
) -> int:
    """Oturuma mesaj ekler ve mesaj ID'sini döner."""
    db = get_db()
    tool_calls_json = json.dumps(tool_calls, ensure_ascii=False) if tool_calls else None
    cursor = db.execute(
        """
        INSERT INTO messages (session_id, role, content, tool_calls)
        VALUES (?, ?, ?, ?)
        """,
        (session_id, role, content, tool_calls_json),
    )
    db.commit()
    return int(cursor.lastrowid or 0)


def suggest_title(content: str) -> str:
    """Create a compact, local topic label without an extra model request."""
    plain = re.sub(r"[\\`*_~>#]", "", content).strip()
    plain = re.sub(r"\s+", " ", plain)
    plain = re.sub(r"^(selam|merhaba|hey|s.a\.?|günaydın|iyi akşamlar)[!,. ]*", "", plain, flags=re.I)
    plain = re.sub(r"^(bana|lütfen|acaba|şunu|biraz)\s+", "", plain, flags=re.I)
    plain = plain.strip(" .,!?:;")
    if not plain:
        return "Yeni sohbet"
    words = plain.split()
    title = " ".join(words[:7])
    return f"{title}…" if len(words) > 7 else title[:64]


def set_title_from_first_user_message(session_id: int, content: str) -> None:
    """Persist a topic label once, leaving already titled sessions untouched."""
    db = get_db()
    db.execute(
        "UPDATE sessions SET title = ? WHERE id = ? AND (title IS NULL OR title = '')",
        (suggest_title(content), session_id),
    )
    db.commit()


def get_session_messages(session_id: int) -> list[dict[str, Any]]:
    """Oturuma ait mesajları listeler."""
    db = get_db()
    cursor = db.execute(
        """
        SELECT id, role, content, tool_calls, created_at
        FROM messages
        WHERE session_id = ?
        ORDER BY id ASC
        """,
        (session_id,),
    )
    messages: list[dict[str, Any]] = []
    for row in cursor.fetchall():
        tc = None
        if row["tool_calls"]:
            try:
                tc = json.loads(row["tool_calls"])
            except ValueError:
                tc = row["tool_calls"]
        messages.append(
            {
                "id": row["id"],
                "role": row["role"],
                "content": row["content"],
                "tool_calls": tc,
                "created_at": row["created_at"],
            }
        )
    return messages


def delete_session(session_id: int) -> bool:
    """Delete a completed session and its messages. Returns whether it existed."""
    db = get_db()
    db.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
    cursor = db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    db.commit()
    return cursor.rowcount > 0


def delete_completed_sessions() -> int:
    """Delete all completed sessions while preserving the active conversation."""
    db = get_db()
    db.execute("DELETE FROM messages WHERE session_id IN (SELECT id FROM sessions WHERE ended_at IS NOT NULL)")
    cursor = db.execute("DELETE FROM sessions WHERE ended_at IS NOT NULL")
    db.commit()
    return cursor.rowcount


def _session_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Session sorgu satırını WebSocket'e uygun sözlüğe dönüştürür."""
    title = (row["title"] or "").strip() or suggest_title(row["first_user_message"] or "")
    return {
        "id": row["id"],
        "started_at": row["started_at"],
        "ended_at": row["ended_at"],
        "summary": row["summary"] or "",
        "message_count": row["actual_message_count"],
        "provider_used": row["provider_used"] or "",
        "title": title or "Yeni sohbet",
    }


def list_sessions(limit: int = 30) -> list[dict[str, Any]]:
    """En yeni session'ları başlık ve güncel mesaj sayısıyla listeler."""
    safe_limit = max(1, min(int(limit), 100))
    db = get_db()
    cursor = db.execute(
        """
        SELECT
            s.id,
            s.started_at,
            s.ended_at,
            s.summary,
            s.provider_used,
            s.title,
            (
                SELECT COUNT(*)
                FROM messages m
                WHERE m.session_id = s.id
            ) AS actual_message_count,
            (
                SELECT m.content
                FROM messages m
                WHERE m.session_id = s.id AND m.role = 'user'
                ORDER BY m.id ASC
                LIMIT 1
            ) AS first_user_message
        FROM sessions s
        ORDER BY s.id DESC
        LIMIT ?
        """,
        (safe_limit,),
    )
    return [_session_row_to_dict(row) for row in cursor.fetchall()]


def get_session(session_id: int) -> dict[str, Any] | None:
    """Tek session'ın metadata'sını getirir; bulunamazsa None döner."""
    db = get_db()
    row = db.execute(
        """
        SELECT
            s.id,
            s.started_at,
            s.ended_at,
            s.summary,
            s.provider_used,
            s.title,
            (
                SELECT COUNT(*)
                FROM messages m
                WHERE m.session_id = s.id
            ) AS actual_message_count,
            (
                SELECT m.content
                FROM messages m
                WHERE m.session_id = s.id AND m.role = 'user'
                ORDER BY m.id ASC
                LIMIT 1
            ) AS first_user_message
        FROM sessions s
        WHERE s.id = ?
        """,
        (session_id,),
    ).fetchone()
    return _session_row_to_dict(row) if row else None


def rename_session(session_id: int, title: str) -> str | None:
    """Give a conversation a new title; returns None when it does not exist."""
    clean = " ".join(title.split())[:80]
    if not clean:
        raise ValueError(text("Başlık boş olamaz.", "The title cannot be empty."))
    db = get_db()
    cursor = db.execute("UPDATE sessions SET title = ? WHERE id = ?", (clean, session_id))
    db.commit()
    return clean if cursor.rowcount else None


def search_sessions(query: str, limit: int = 30) -> list[dict[str, Any]]:
    """Conversations that contain every word, best match first, with a short excerpt."""
    words = re.findall(r"\w+", query)
    if not words:
        return []
    expression = " ".join(f'"{word}"*' for word in words)
    rows = (
        get_db()
        .execute(
            """
            SELECT m.session_id, snippet(messages_fts, 0, '', '', '…', 16) AS excerpt
            FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid
            WHERE messages_fts MATCH ? AND m.role IN ('user', 'assistant')
            ORDER BY rank LIMIT 500
            """,
            (expression,),
        )
        .fetchall()
    )
    excerpts: dict[int, str] = {}
    for row in rows:
        excerpts.setdefault(row["session_id"], row["excerpt"])
    found = []
    for session_id, excerpt in list(excerpts.items())[: max(1, min(limit, 100))]:
        session = get_session(session_id)
        if session is not None:
            found.append({**session, "excerpt": excerpt})
    return found


def export_session(session_id: int) -> tuple[str, str] | None:
    """Return a file name and the conversation as Markdown."""
    session = get_session(session_id)
    if session is None:
        return None
    lines = [f"# {session['title']}", "", str(session["started_at"]), ""]
    for message in get_session_messages(session_id):
        if message["role"] in {"user", "assistant"} and message["content"]:
            speaker = "Hoolo" if message["role"] == "assistant" else text("Sen", "You")
            lines += [f"**{speaker}:**", "", message["content"], ""]
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", session["title"]).strip(" .")[:60] or "sohbet"
    return f"{name}.md", "\n".join(lines)


def get_recent_summaries(n: int = 2) -> list[str]:
    """Son n adet sonlandırılmış oturumun özetlerini döner."""
    db = get_db()
    cursor = db.execute(
        """
        SELECT summary
        FROM sessions
        WHERE summary IS NOT NULL AND summary != ''
        ORDER BY id DESC
        LIMIT ?
        """,
        (n,),
    )
    return [row["summary"] for row in cursor.fetchall()]


def format_summaries_for_prompt(summaries: list[str], token_limit: int = 400) -> str:
    """Oturum özetlerini prompt formatına çevirir ve token limitine göre kırpar."""
    valid_summaries = [s.strip() for s in summaries if s and s.strip()]
    if not valid_summaries:
        return ""

    lines: list[str] = ["[ÖNCEKİ OTURUMLAR]"]
    current_tokens = len(lines[0]) // 4

    for summary in valid_summaries:
        line = f"- {summary}"
        line_tokens = len(line) // 4 + 1
        if current_tokens + line_tokens > token_limit:
            break
        lines.append(line)
        current_tokens += line_tokens

    if len(lines) == 1:
        return ""

    return "\n".join(lines)


class SessionManager:
    """Oturum ve mesaj işlemlerini yöneten sınıf."""

    @staticmethod
    def create_session(provider_used: str = "") -> int:
        """Yeni oturum oluşturur."""
        return create_session(provider_used)

    @staticmethod
    def end_session(session_id: int, summary: str = "") -> None:
        """Oturumu sonlandırır."""
        end_session(session_id, summary)

    @staticmethod
    def reopen_session(session_id: int) -> None:
        """Continue a finished conversation."""
        reopen_session(session_id)

    @staticmethod
    def recover_open_sessions() -> int:
        """Beklenmeyen kapanışlardan açık kalan oturumları sonlandırır."""
        return recover_open_sessions()

    @staticmethod
    def add_message(
        session_id: int,
        role: str,
        content: str,
        tool_calls: list[Any] | None = None,
    ) -> int:
        """Oturuma mesaj ekler."""
        return add_message(session_id, role, content, tool_calls)

    @staticmethod
    def set_title_from_first_user_message(session_id: int, content: str) -> None:
        set_title_from_first_user_message(session_id, content)

    @staticmethod
    def get_session_messages(session_id: int) -> list[dict[str, Any]]:
        """Oturum mesajlarını getirir."""
        return get_session_messages(session_id)

    @staticmethod
    def list_sessions(limit: int = 30) -> list[dict[str, Any]]:
        """En yeni session'ları listeler."""
        return list_sessions(limit)

    @staticmethod
    def get_session(session_id: int) -> dict[str, Any] | None:
        """Tek session metadata'sını getirir."""
        return get_session(session_id)

    @staticmethod
    def delete_session(session_id: int) -> bool:
        return delete_session(session_id)

    @staticmethod
    def delete_completed_sessions() -> int:
        return delete_completed_sessions()

    @staticmethod
    def get_recent_summaries(n: int = 2) -> list[str]:
        """Son oturum özetlerini getirir."""
        return get_recent_summaries(n)

    @staticmethod
    def format_summaries_for_prompt(summaries: list[str], token_limit: int = 400) -> str:
        """Özetleri prompt formatına çevirir."""
        return format_summaries_for_prompt(summaries, token_limit)
