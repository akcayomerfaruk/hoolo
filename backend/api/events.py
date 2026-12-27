"""Forwards agent events to the interface and mirrors the state it shows."""

from __future__ import annotations

from typing import Any

from api.connection import manager
from api.runtime import configure_provider_runtime, state
from config.settings import Settings
from core.bus import EventBus

FORWARDED_EVENTS = (
    "agent.state_changed",
    "conversation.new.succeeded",
    "conversation.new.failed",
    "conversation.resume.succeeded",
    "conversation.resume.failed",
    "conversation.temporary.succeeded",
    "conversation.temporary.failed",
    "conversation.session.changed",
    "message.assistant",
    "message.system",
    "gemini.model.active",
    "tool.executing",
    "tool.completed",
    "tool.approval.requested",
    "tool.approval.resolved",
    "stt.listening",
    "stt.stopped",
    "stt.no_input",
    "stt.transcript",
    "job.triggered",
    "job.completed",
    "job.failed",
    "job.notification",
    "reminder.due",
    "alarm.ringing",
    "alarm.stopped",
    "alarm.response.succeeded",
    "alarm.response.failed",
    "automation.started",
    "automation.completed",
    "automation.failed",
    "automation.cancelled",
    "automation.missed",
    "automation.notification",
    "automation.rejected",
    "automations.changed",
    "notes.changed",
    "words.changed",
    "focus.changed",
    "screen_control.changed",
    "live.screen.requested",
    "long_task.updated",
    "long_tasks.recovered",
    "personalization.suggestion",
    "computer.power.pending",
    "computer.power.cancelled",
    "computer.power.failed",
)


def _on_session_changed(session_id: int | None, **_details: Any) -> None:
    state.active_session_id = session_id


def _on_agent_state_changed(state_name: str, voice_reply_enabled: bool) -> None:
    state.agent_state = state_name
    state.voice_reply_enabled = voice_reply_enabled


def _on_model_active(model: str) -> None:
    if model:
        state.gemini_model = model


def _on_providers_applied(settings: Settings) -> None:
    configure_provider_runtime(settings)
    manager.broadcast_threadsafe({"type": "settings.providers.applied", "payload": {}})


def _on_user_message(source: str = "ui", **details: Any) -> None:
    """Every window shows the question; the one it was typed in recognises itself by `origin`."""
    manager.broadcast_threadsafe({"type": "message.user", "payload": {"source": source, **details}})


def _forward(event_name: str) -> Any:
    def handler(**payload: Any) -> None:
        manager.broadcast_threadsafe({"type": event_name, "payload": payload})

    return handler


def connect_events(bus: EventBus) -> None:
    bus.on("conversation.session.changed", _on_session_changed)
    bus.on(
        "agent.state_changed",
        lambda state, voice_reply_enabled=True: _on_agent_state_changed(state, voice_reply_enabled),
    )
    bus.on("providers.applied", _on_providers_applied)
    bus.on("message.user", _on_user_message)
    bus.on("gemini.model.active", _on_model_active)
    for event_name in FORWARDED_EVENTS:
        bus.on(event_name, _forward(event_name))
