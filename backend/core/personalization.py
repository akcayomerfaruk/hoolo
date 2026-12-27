"""Single guarded exit for proactive user-facing suggestions."""

from __future__ import annotations

from datetime import datetime

from core.bus import bus
from memory.personalization import (
    can_emit_proactive_suggestion,
    record_proactive_suggestion,
    suggestion_fingerprint,
)


def emit_proactive_suggestion(*, topic: str, message: str, now: datetime | None = None) -> tuple[bool, str]:
    """Emit only when user settings, quiet hours and deduplication allow it."""
    clean_topic = " ".join(topic.split())
    clean_message = " ".join(message.split())
    if not clean_topic or not clean_message:
        raise ValueError("Proaktif öneri konusu ve mesajı boş olamaz.")
    fingerprint = suggestion_fingerprint(clean_topic, clean_message)
    allowed, reason = can_emit_proactive_suggestion(
        topic=clean_topic,
        fingerprint=fingerprint,
        now=now,
    )
    if not allowed:
        return False, reason
    record_proactive_suggestion(topic=clean_topic, fingerprint=fingerprint, now=now)
    bus.emit("personalization.suggestion", topic=clean_topic, message=clean_message)
    return True, "emitted"
