"""Chat messages, microphone commands and the live status panel."""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from pydantic import Field

from api.protocol import Context, Payload, RequestError, Router
from api.runtime import state
from api.system_metrics import system_snapshot
from config.settings import Settings
from core.bus import bus
from core.messages import msg

router = Router()


class UserMessage(Payload):
    content: Annotated[str, Field(max_length=32_000)]
    document_ids: Annotated[list[str], Field(max_length=10)] = Field(default_factory=list)
    origin: Annotated[str, Field(max_length=64)] = ""


class AgentCommand(Payload):
    command: Literal["pause", "resume", "stop_tts", "finish_dictation", "voice_reply", "cancel"]
    enabled: bool | None = None


class ModelSelection(Payload):
    model: str


class Empty(Payload):
    pass


@router.on("message.user", correlate=())
async def send_message(_context: Context, data: UserMessage) -> None:
    content = data.content.strip()
    if content:
        bus.emit("message.user", content=content, document_ids=data.document_ids, origin=data.origin)


@router.on("agent.command", correlate=())
async def run_command(_context: Context, data: AgentCommand) -> None:
    if data.command != "voice_reply":
        bus.emit("agent.command", command=data.command)
    elif data.enabled is not None:
        bus.emit("agent.command", command=data.command, enabled=data.enabled)
    else:
        raise RequestError(msg("request.invalid"))


@router.on("gemini.model.select", correlate=())
async def select_model(_context: Context, data: ModelSelection) -> None:
    if data.model not in Settings.load().gemini_models:
        raise RequestError(msg("model.unknown"))
    bus.emit("gemini.model.select", model=data.model)


@router.on("system.snapshot", correlate=())
async def send_snapshot(context: Context, data: Empty) -> None:
    snapshot = await asyncio.to_thread(system_snapshot)
    await context.reply(
        "system.snapshot",
        **snapshot,
        agent_state=state.agent_state,
        voice_reply_enabled=state.voice_reply_enabled,
    )
