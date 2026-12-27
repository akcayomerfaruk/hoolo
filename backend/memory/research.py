"""Persistent source metadata and briefing history for the local research feature."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from memory.db import get_db


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def list_sources(*, category: str = "technology") -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in get_db().execute(
            "SELECT * FROM research_sources WHERE enabled = 1 AND category = ? ORDER BY title", (category,)
        )
    ]


def get_preferences() -> dict[str, list[str]]:
    row = (
        get_db()
        .execute("SELECT interests_json, excluded_topics_json FROM research_preferences WHERE id = 1")
        .fetchone()
    )
    if row is None:
        return {"interests": ["technology"], "excluded_topics": []}
    return {"interests": json.loads(row["interests_json"]), "excluded_topics": json.loads(row["excluded_topics_json"])}


def update_preferences(*, interests: list[str], excluded_topics: list[str]) -> dict[str, list[str]]:
    if not all(isinstance(item, str) and 0 < len(item.strip()) <= 80 for item in interests + excluded_topics):
        raise ValueError("Araştırma tercihleri geçersiz.")
    get_db().execute(
        "UPDATE research_preferences SET interests_json = ?, excluded_topics_json = ?, updated_at = ? WHERE id = 1",
        (
            json.dumps(sorted({item.strip() for item in interests})),
            json.dumps(sorted({item.strip() for item in excluded_topics})),
            _now(),
        ),
    )
    get_db().commit()
    return get_preferences()


def upsert_item(
    *, source_id: str, normalized_url: str, url: str, title: str, title_key: str, published_at: str | None
) -> str:
    conn = get_db()
    row = conn.execute(
        "SELECT id FROM research_items WHERE source_id = ? AND normalized_url = ?", (source_id, normalized_url)
    ).fetchone()
    if row:
        return str(row["id"])
    item_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO research_items"
        "(id, source_id, normalized_url, url, title, title_key, published_at, fetched_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (item_id, source_id, normalized_url, url, title[:400], title_key[:400], published_at, _now()),
    )
    conn.commit()
    return item_id


def create_briefing(*, topic: str, status: str, item_ids: list[str], errors: list[str]) -> dict[str, Any]:
    briefing_id = str(uuid.uuid4())
    created_at = _now()
    get_db().execute(
        "INSERT INTO research_briefings(id, topic, status, created_at, item_ids_json, errors_json) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (briefing_id, topic, status, created_at, json.dumps(item_ids), json.dumps(errors)),
    )
    get_db().commit()
    return {
        "id": briefing_id,
        "topic": topic,
        "status": status,
        "created_at": created_at,
        "item_ids": item_ids,
        "errors": errors,
    }


def latest_briefing(*, topic: str = "technology") -> dict[str, Any] | None:
    row = (
        get_db()
        .execute("SELECT * FROM research_briefings WHERE topic = ? ORDER BY created_at DESC LIMIT 1", (topic,))
        .fetchone()
    )
    if row is None:
        return None
    result = dict(row)
    result["item_ids"] = json.loads(result.pop("item_ids_json"))
    result["errors"] = json.loads(result.pop("errors_json"))
    return result


def get_items(item_ids: list[str]) -> list[dict[str, Any]]:
    if not item_ids:
        return []
    placeholders = ",".join("?" for _ in item_ids)
    rows = (
        get_db()
        .execute(
            f"""
            SELECT research_items.*, research_sources.title AS source_title, research_sources.domain AS source_domain
            FROM research_items JOIN research_sources ON research_sources.id = research_items.source_id
            WHERE research_items.id IN ({placeholders})
            """,  # noqa: S608 - only question marks are inserted
            item_ids,
        )
        .fetchall()
    )
    by_id = {row["id"]: dict(row) for row in rows}
    return [by_id[item_id] for item_id in item_ids if item_id in by_id]
