"""State shared by request handlers and the agent's event stream."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from config.provider_status import build_provider_settings_snapshot
from config.settings import Settings


@dataclass
class RuntimeState:
    active_session_id: int | None = None
    agent_state: str = "PAUSED"
    voice_reply_enabled: bool = True
    provider_selections: dict[str, str] | None = None
    gemini_model: str | None = None
    shutdown: Callable[[], None] | None = None


state = RuntimeState()


def configure_shutdown(callback: Callable[[], None] | None) -> None:
    """Register the callback that ends the server gracefully."""
    state.shutdown = callback


def configure_provider_runtime(settings: Settings) -> None:
    """Record startup providers and the session-only active Gemini model."""
    state.provider_selections = {
        "llm": settings.llm_provider,
        "stt": settings.stt_provider,
        "tts": settings.tts_provider,
    }
    state.gemini_model = settings.gemini_model
    state.voice_reply_enabled = settings.voice_reply_enabled


async def provider_snapshot(settings: Settings) -> dict[str, Any]:
    return await build_provider_settings_snapshot(
        settings,
        state.provider_selections,
        state.gemini_model,
    )
