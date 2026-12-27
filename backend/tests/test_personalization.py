from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from core.personalization import emit_proactive_suggestion
from core.session import Session
from core.voice import VoiceController
from memory.db import MIGRATIONS, get_db
from memory.facts import (
    clear_fact_category,
    delete_fact_by_id,
    get_fact,
    list_facts,
    search_facts,
    update_fact,
    upsert_fact,
)
from memory.personalization import get_personalization_settings, update_personalization_settings


class _TTS:
    async def speak(self, _text: str) -> None:
        return None

    async def stop(self) -> None:
        return None


def test_migration_creates_user_controlled_personalization_schema(isolated_db) -> None:
    db = get_db()
    assert db.execute("SELECT version FROM schema_version").fetchone()[0] == len(MIGRATIONS)
    columns = {row[1] for row in db.execute("PRAGMA table_info(facts)").fetchall()}
    assert {"source", "source_session_id", "sensitivity", "updated_at", "use_count"}.issubset(columns)
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}
    assert {"personalization_settings", "proactive_suggestion_history"}.issubset(tables)


def test_fact_crud_exposes_provenance_and_usage(isolated_db) -> None:
    fact = upsert_fact("preference", "kahve", "şekersiz", priority=4, source="user_approved")
    assert fact["source"] == "user_approved"
    assert fact["use_count"] == 0

    assert get_fact("preference", "kahve") == "şekersiz"
    assert search_facts("kahve")[0]["id"] == fact["id"]
    listed = list_facts(category="preference")
    assert listed[0]["use_count"] == 2
    assert listed[0]["last_access"] is not None

    changed = update_fact(fact["id"], category="project", key="hoolo", value="kişisel asistan", priority=5)
    assert changed["category"] == "project"
    assert changed["source"] == "user_interface"
    assert clear_fact_category("preference") == 0
    assert delete_fact_by_id(fact["id"])
    assert list_facts() == []


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("api_key", "değer"),
        ("not", "sk-abcdefghijklmnopqrstuvwxyz123456"),
        ("kart", "4111 1111 1111 1111"),
    ],
)
def test_sensitive_values_are_rejected_by_default(isolated_db, key: str, value: str) -> None:
    with pytest.raises(ValueError, match="kaydedilmez"):
        upsert_fact("note", key, value)


def test_routines_are_not_accepted_as_memory_category(isolated_db) -> None:
    with pytest.raises(ValueError, match="kategori"):
        upsert_fact("routine", "sabah", "haber özeti")


def test_proactive_policy_defaults_to_off_and_respects_quiet_hours_and_duplicates(isolated_db) -> None:
    defaults = get_personalization_settings()
    assert defaults["automatic_memory_enabled"] is False
    assert defaults["proactive_enabled"] is False

    update_personalization_settings(
        proactive_enabled=True,
        quiet_start="22:00",
        quiet_end="08:00",
        proactive_frequency="daily",
        proactive_topics=["gündem"],
    )
    noon = datetime(2030, 1, 1, 12, tzinfo=UTC)
    with patch("core.personalization.bus.emit") as emit:
        assert emit_proactive_suggestion(topic="gündem", message="Yeni bir gelişme var.", now=noon) == (True, "emitted")
        assert emit_proactive_suggestion(
            topic="gündem", message="Yeni bir gelişme var.", now=noon + timedelta(hours=1)
        ) == (False, "duplicate")
        assert emit_proactive_suggestion(topic="spor", message="Maç sonucu.", now=noon) == (False, "topic_disabled")
        assert emit_proactive_suggestion(topic="gündem", message="Gece gelişmesi.", now=noon.replace(hour=23)) == (
            False,
            "quiet_hours",
        )
    emit.assert_called_once_with("personalization.suggestion", topic="gündem", message="Yeni bir gelişme var.")


def test_temporary_session_cannot_execute_save_memory(isolated_db) -> None:
    tts = _TTS()
    session = Session(
        llm=SimpleNamespace(),
        tts=tts,
        context_builder=SimpleNamespace(),
        session_id=None,
        voice=VoiceController(tts),
        persist=False,
    )
    with patch("core.session.ToolGateway.execute", new=AsyncMock()) as execute:
        result = asyncio.run(
            session._execute_tool_call(
                SimpleNamespace(name="save_memory", args={"category": "note", "key": "x", "value": "y"}), {}
            )
        )
    assert "Geçici sohbet" in result
    execute.assert_not_awaited()
