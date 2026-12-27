"""User-controlled proactive preference and suggestion deduplication policy."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from core.messages import text
from memory.db import get_db

_TIME_PATTERN = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_FREQUENCY_WINDOWS = {
    "low": timedelta(days=3),
    "daily": timedelta(days=1),
    "high": timedelta(hours=6),
}


def _clean_topics(topics: list[str]) -> list[str]:
    if len(topics) > 20:
        raise ValueError(text("En fazla 20 proaktif konu seçilebilir.", "At most 20 topics can be chosen."))
    cleaned: list[str] = []
    for topic in topics:
        value = " ".join(topic.split())
        if not 1 <= len(value) <= 80:
            raise ValueError(text("Proaktif konu uzunluğu geçersiz.", "A topic is too short or too long."))
        if value.casefold() not in {item.casefold() for item in cleaned}:
            cleaned.append(value)
    return cleaned


def get_personalization_settings() -> dict[str, Any]:
    row = get_db().execute("SELECT * FROM personalization_settings WHERE id = 1").fetchone()
    if row is None:
        raise RuntimeError("Kişiselleştirme ayarları bulunamadı.")
    return {
        "automatic_memory_enabled": bool(row["automatic_memory_enabled"]),
        "proactive_enabled": bool(row["proactive_enabled"]),
        "quiet_start": row["quiet_start"],
        "quiet_end": row["quiet_end"],
        "proactive_frequency": row["proactive_frequency"],
        "proactive_topics": json.loads(row["proactive_topics_json"]),
        "updated_at": row["updated_at"],
    }


def update_personalization_settings(
    *,
    proactive_enabled: bool,
    quiet_start: str,
    quiet_end: str,
    proactive_frequency: str,
    proactive_topics: list[str],
) -> dict[str, Any]:
    if not isinstance(proactive_enabled, bool):
        raise ValueError("Proaktif öneri ayarı geçersiz.")
    if not _TIME_PATTERN.fullmatch(quiet_start) or not _TIME_PATTERN.fullmatch(quiet_end):
        raise ValueError(text("Sessiz saatler HH:MM biçiminde olmalı.", "Quiet hours must look like 22:00."))
    if proactive_frequency not in _FREQUENCY_WINDOWS:
        raise ValueError("Proaktif öneri sıklığı geçersiz.")
    topics = _clean_topics(proactive_topics)
    db = get_db()
    db.execute(
        """
        UPDATE personalization_settings
        SET proactive_enabled = ?, quiet_start = ?, quiet_end = ?, proactive_frequency = ?,
            proactive_topics_json = ?, automatic_memory_enabled = 0, updated_at = CURRENT_TIMESTAMP
        WHERE id = 1
        """,
        (int(proactive_enabled), quiet_start, quiet_end, proactive_frequency, json.dumps(topics, ensure_ascii=False)),
    )
    db.commit()
    return get_personalization_settings()


def _minutes(value: str) -> int:
    hour, minute = value.split(":", 1)
    return int(hour) * 60 + int(minute)


def is_quiet_time(now: datetime, quiet_start: str, quiet_end: str) -> bool:
    current = now.hour * 60 + now.minute
    start = _minutes(quiet_start)
    end = _minutes(quiet_end)
    if start == end:
        return True
    if start < end:
        return start <= current < end
    return current >= start or current < end


def suggestion_fingerprint(topic: str, content: str) -> str:
    normalized = " ".join(f"{topic} {content}".casefold().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def can_emit_proactive_suggestion(
    *,
    topic: str,
    fingerprint: str,
    now: datetime | None = None,
) -> tuple[bool, str]:
    settings = get_personalization_settings()
    current = (now or datetime.now().astimezone()).astimezone()
    if not settings["proactive_enabled"]:
        return False, "disabled"
    if settings["proactive_topics"] and topic.casefold() not in {
        item.casefold() for item in settings["proactive_topics"]
    }:
        return False, "topic_disabled"
    if is_quiet_time(current, settings["quiet_start"], settings["quiet_end"]):
        return False, "quiet_hours"
    row = (
        get_db()
        .execute(
            "SELECT suggested_at FROM proactive_suggestion_history WHERE fingerprint = ?",
            (fingerprint,),
        )
        .fetchone()
    )
    if row is not None:
        previous = datetime.fromisoformat(row["suggested_at"])
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=UTC)
        if current.astimezone(UTC) - previous.astimezone(UTC) < _FREQUENCY_WINDOWS[settings["proactive_frequency"]]:
            return False, "duplicate"
    return True, "allowed"


def record_proactive_suggestion(*, topic: str, fingerprint: str, now: datetime | None = None) -> None:
    current = (now or datetime.now(UTC)).astimezone(UTC).isoformat()
    db = get_db()
    db.execute(
        """
        INSERT INTO proactive_suggestion_history(fingerprint, topic, suggested_at)
        VALUES (?, ?, ?)
        ON CONFLICT(fingerprint) DO UPDATE SET topic = excluded.topic, suggested_at = excluded.suggested_at
        """,
        (fingerprint, topic, current),
    )
    db.commit()
