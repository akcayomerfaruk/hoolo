"""User-controlled long-term memory records and FTS search."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from core.messages import text
from memory.db import get_db

FACT_CATEGORIES = ("identity", "preference", "project", "note")
FACT_SOURCES = ("legacy", "user_approved", "user_interface")
_SENSITIVE_KEY_MARKERS = (
    "password",
    "parola",
    "sifre",
    "şifre",
    "secret",
    "token",
    "api_key",
    "apikey",
    "credit_card",
    "kart_no",
    "cvv",
    "iban",
    "private_key",
)
_SENSITIVE_VALUE_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._-]{16,}\b"),
    re.compile(r"\b(?:\d[ -]*?){16}\b"),
)


def _clean_record(category: str, key: str, value: str, priority: int) -> tuple[str, str, str, int]:
    clean_category = category.strip().casefold()
    clean_key = " ".join(key.split())
    clean_value = value.strip()
    if clean_category not in FACT_CATEGORIES:
        raise ValueError("Hafıza kategorisi identity, preference, project veya note olmalı.")
    if not 1 <= len(clean_key) <= 120 or not 1 <= len(clean_value) <= 2_000:
        raise ValueError(
            text("Hafıza anahtarı veya değeri geçersiz uzunlukta.", "The subject or the fact is too short or too long.")
        )
    if not isinstance(priority, int) or not 1 <= priority <= 5:
        raise ValueError("Hafıza önceliği 1 ile 5 arasında olmalı.")
    normalized_key = clean_key.casefold().replace("-", "_").replace(" ", "_")
    if any(marker in normalized_key for marker in _SENSITIVE_KEY_MARKERS):
        raise ValueError(
            text(
                "Parola, token, ödeme veya benzeri hassas bilgiler Hoolo hafızasına kaydedilmez.",
                "Passwords, payment details and similar secrets are not kept in memory.",
            )
        )
    if any(pattern.search(clean_value) for pattern in _SENSITIVE_VALUE_PATTERNS):
        raise ValueError(
            text(
                "Secret, token veya ödeme bilgisi biçimindeki değer Hoolo hafızasına kaydedilmez.",
                "This looks like a secret or a payment detail, so it is not kept in memory.",
            )
        )
    return clean_category, clean_key, clean_value, priority


def _row_to_fact(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "category": row["category"],
        "key": row["key"],
        "value": row["value"],
        "priority": row["priority"],
        "source": row["source"],
        "source_session_id": row["source_session_id"],
        "sensitivity": row["sensitivity"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "last_access": row["last_access"],
        "use_count": row["use_count"],
    }


def upsert_fact(
    category: str,
    key: str,
    value: str,
    priority: int = 2,
    *,
    source: str = "user_approved",
    source_session_id: int | None = None,
) -> dict[str, Any]:
    """Create or update one non-sensitive record with provenance."""
    clean_category, clean_key, clean_value, clean_priority = _clean_record(category, key, value, priority)
    if source not in FACT_SOURCES:
        raise ValueError("Hafıza kaynağı geçersiz.")
    db = get_db()
    db.execute(
        """
        INSERT INTO facts(
            category, key, value, priority, last_access, source,
            source_session_id, sensitivity, updated_at, use_count
        )
        VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, ?, ?, 'normal', CURRENT_TIMESTAMP, 0)
        ON CONFLICT(category, key) DO UPDATE SET
            value = excluded.value,
            priority = excluded.priority,
            source = excluded.source,
            source_session_id = excluded.source_session_id,
            sensitivity = 'normal',
            updated_at = CURRENT_TIMESTAMP
        """,
        (clean_category, clean_key, clean_value, clean_priority, source, source_session_id),
    )
    db.commit()
    row = db.execute(
        "SELECT * FROM facts WHERE category = ? AND key = ?",
        (clean_category, clean_key),
    ).fetchone()
    return _row_to_fact(row)


def get_fact(category: str, key: str) -> str | None:
    """Read a record and update its usage metadata."""
    db = get_db()
    row = db.execute(
        "SELECT id, value FROM facts WHERE category = ? AND key = ? AND sensitivity = 'normal'",
        (category, key),
    ).fetchone()
    if row is None:
        return None
    db.execute(
        "UPDATE facts SET last_access = CURRENT_TIMESTAMP, use_count = use_count + 1 WHERE id = ?",
        (row["id"],),
    )
    db.commit()
    return str(row["value"])


def list_facts(*, category: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """Return records for the user-facing 'what Hoolo knows' view."""
    if category is not None and category not in FACT_CATEGORIES:
        raise ValueError("Hafıza kategorisi geçersiz.")
    bounded_limit = max(1, min(int(limit), 500))
    db = get_db()
    if category is None:
        rows = db.execute(
            "SELECT * FROM facts ORDER BY category, priority DESC, updated_at DESC, id DESC LIMIT ?",
            (bounded_limit,),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM facts WHERE category = ? ORDER BY priority DESC, updated_at DESC, id DESC LIMIT ?",
            (category, bounded_limit),
        ).fetchall()
    return [_row_to_fact(row) for row in rows]


def update_fact(
    fact_id: int,
    *,
    category: str,
    key: str,
    value: str,
    priority: int,
) -> dict[str, Any] | None:
    """Edit one exact user-selected record."""
    clean_category, clean_key, clean_value, clean_priority = _clean_record(category, key, value, priority)
    db = get_db()
    try:
        cursor = db.execute(
            """
            UPDATE facts
            SET category = ?, key = ?, value = ?, priority = ?, source = 'user_interface',
                sensitivity = 'normal', updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (clean_category, clean_key, clean_value, clean_priority, fact_id),
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    if cursor.rowcount == 0:
        return None
    row = db.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone()
    return _row_to_fact(row)


def delete_fact(category: str, key: str) -> bool:
    db = get_db()
    cursor = db.execute("DELETE FROM facts WHERE category = ? AND key = ?", (category, key))
    db.commit()
    return cursor.rowcount > 0


def delete_fact_by_id(fact_id: int) -> bool:
    db = get_db()
    cursor = db.execute("DELETE FROM facts WHERE id = ?", (fact_id,))
    db.commit()
    return cursor.rowcount > 0


def clear_fact_category(category: str) -> int:
    if category not in FACT_CATEGORIES:
        raise ValueError("Hafıza kategorisi geçersiz.")
    db = get_db()
    cursor = db.execute("DELETE FROM facts WHERE category = ?", (category,))
    db.commit()
    return cursor.rowcount


def _touch_results(results: list[dict[str, Any]]) -> None:
    if not results:
        return
    db = get_db()
    db.executemany(
        "UPDATE facts SET last_access = CURRENT_TIMESTAMP, use_count = use_count + 1 WHERE id = ?",
        [(item["id"],) for item in results],
    )
    db.commit()


def search_facts(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Search non-sensitive records and record their use."""
    db = get_db()
    cleaned = query.strip()
    if not cleaned:
        return []
    rows: list[Any] = []
    try:
        words = [word.replace('"', '""') for word in cleaned.split() if word]
        fts_query = " ".join(f'"{word}"' for word in words)
        rows = db.execute(
            """
            SELECT f.* FROM facts_fts fts
            JOIN facts f ON fts.rowid = f.id
            WHERE facts_fts MATCH ? AND f.sensitivity = 'normal'
            ORDER BY rank LIMIT ?
            """,
            (fts_query, max(1, min(limit, 50))),
        ).fetchall()
    except sqlite3.OperationalError:
        # Text such as a lone quote is not a valid full-text query.
        rows = []
    if not rows:
        pattern = f"%{cleaned}%"
        rows = db.execute(
            """
            SELECT * FROM facts
            WHERE sensitivity = 'normal' AND (key LIKE ? OR value LIKE ? OR category LIKE ?)
            ORDER BY priority DESC, last_access DESC LIMIT ?
            """,
            (pattern, pattern, pattern, max(1, min(limit, 50))),
        ).fetchall()
    results = [_row_to_fact(row) for row in rows]
    _touch_results(results)
    return results


def get_hot_facts(min_priority: int = 4, token_limit: int = 500) -> str:
    db = get_db()
    rows = db.execute(
        """
        SELECT id, category, key, value FROM facts
        WHERE priority >= ? AND sensitivity = 'normal'
        ORDER BY priority DESC, last_access DESC
        """,
        (min_priority,),
    ).fetchall()
    if not rows:
        return ""
    lines = ["[KULLANICI TARAFINDAN ONAYLANMIŞ BİLGİLER]"]
    used_ids: list[int] = []
    current_tokens = len(lines[0]) // 4
    for row in rows:
        line = f"  {row['category']}/{row['key']}: {row['value']}"
        line_tokens = len(line) // 4 + 1
        if current_tokens + line_tokens > token_limit:
            break
        lines.append(line)
        used_ids.append(row["id"])
        current_tokens += line_tokens
    if not used_ids:
        return ""
    db.executemany(
        "UPDATE facts SET last_access = CURRENT_TIMESTAMP, use_count = use_count + 1 WHERE id = ?",
        [(fact_id,) for fact_id in used_ids],
    )
    db.commit()
    return "\n".join(lines)


def preview_delete_by_match(match_text: str, limit: int = 10) -> list[dict[str, Any]]:
    return search_facts(match_text, limit=limit)


def delete_by_match(match_text: str) -> str:
    matched = search_facts(match_text, limit=10)
    if not matched:
        return "Eşleşen bilgi bulunamadı."
    db = get_db()
    deleted: list[str] = []
    for item in matched:
        cursor = db.execute("DELETE FROM facts WHERE id = ?", (item["id"],))
        if cursor.rowcount:
            deleted.append(f"{item['category']}/{item['key']}")
    db.commit()
    return (
        f"{len(deleted)} adet bilgi silindi: {', '.join(deleted)}" if deleted else "Silinecek eşleşen bilgi bulunamadı."
    )


class FactsManager:
    upsert_fact = staticmethod(upsert_fact)
    get_fact = staticmethod(get_fact)
    delete_fact = staticmethod(delete_fact)
    search_facts = staticmethod(search_facts)
    get_hot_facts = staticmethod(get_hot_facts)
    delete_by_match = staticmethod(delete_by_match)
