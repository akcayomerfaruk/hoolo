"""Live voice conversations: tokens, transcripts and tool calls."""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated, Any, Literal

from fastapi import WebSocket
from pydantic import Field

import actions as tool_registry
from api.connection import manager
from api.protocol import Context, Identifier, Payload, Request, RequestError, Router
from api.runtime import state
from config.settings import Settings
from core.live_session import create_ephemeral_live_session
from core.media_policy import detect_requested_media_service
from core.messages import msg
from core.tool_gateway import ConversationTrust, ToolGateway
from memory.sessions import SessionManager
from providers.base import ToolCall

logger = logging.getLogger(__name__)

router = Router()

MAX_TURNS_PER_SESSION = 64
MAX_REMEMBERED_UTTERANCES = 500


class TokenRequest(Request):
    model: str


class SessionClosed(Payload):
    live_session_id: Identifier


class Transcript(Payload):
    live_session_id: Identifier
    utterance_id: Identifier
    role: Literal["user", "assistant"]
    content: Annotated[str, Field(max_length=8_000)]
    interrupted: bool = False


class ToolRequest(Request):
    live_session_id: Identifier
    turn_id: Identifier
    call_id: Identifier
    name: str
    args: dict[str, Any]
    user_text: Annotated[str, Field(max_length=8_000)] = ""


class LiveSessions:
    """Per-session state that must disappear with the session or its connection."""

    def __init__(self) -> None:
        self.gateways: dict[tuple[str, str], ToolGateway] = {}
        self.trust: dict[str, ConversationTrust] = {}
        self.utterances: dict[str, set[str]] = {}
        self.by_connection: dict[int, set[str]] = {}

    def track(self, websocket: WebSocket, live_session_id: str) -> None:
        self.by_connection.setdefault(id(websocket), set()).add(live_session_id)

    def close(self, websocket: WebSocket, live_session_id: str) -> None:
        self._forget(live_session_id)
        self.by_connection.get(id(websocket), set()).discard(live_session_id)

    def close_connection(self, websocket: WebSocket) -> None:
        for live_session_id in self.by_connection.pop(id(websocket), set()):
            self._forget(live_session_id)

    def is_new_utterance(self, live_session_id: str, utterance_id: str) -> bool:
        seen = self.utterances.setdefault(live_session_id, set())
        if utterance_id in seen:
            return False
        if len(seen) >= MAX_REMEMBERED_UTTERANCES:
            seen.clear()
        seen.add(utterance_id)
        return True

    def gateway(self, live_session_id: str, turn_id: str, user_text: str) -> ToolGateway:
        """One gateway per spoken turn, so a tool cannot run twice for one request."""
        key = (live_session_id, turn_id)
        existing = self.gateways.get(key)
        if existing is not None:
            return existing
        turns = [item for item in self.gateways if item[0] == live_session_id]
        for stale in turns[: max(0, len(turns) - MAX_TURNS_PER_SESSION + 1)]:
            self.gateways.pop(stale, None)
        created = ToolGateway(
            session_id=state.active_session_id,
            requested_media_service=detect_requested_media_service(user_text),
            trust=self.trust.setdefault(live_session_id, ConversationTrust()),
        )
        self.gateways[key] = created
        return created

    def _forget(self, live_session_id: str) -> None:
        for key in [item for item in self.gateways if item[0] == live_session_id]:
            self.gateways.pop(key, None)
        self.utterances.pop(live_session_id, None)
        self.trust.pop(live_session_id, None)


live_sessions = LiveSessions()


@router.on("live.session.token", error_type="live.session.error", correlate=("request_id", "model"))
async def create_token(context: Context, data: TokenRequest) -> None:
    try:
        provisioned = await asyncio.to_thread(create_ephemeral_live_session, Settings.load(), data.model)
    except Exception as exc:
        logger.warning("Gemini Live oturumu hazırlanamadı: %s", exc)
        raise RequestError(str(exc)) from exc
    await context.reply("live.session.token.result", **provisioned)


@router.on("live.session.closed", correlate=())
async def close_session(context: Context, data: SessionClosed) -> None:
    live_sessions.close(context.websocket, data.live_session_id)


@router.on("live.transcript.append", error_type="live.transcript.error", correlate=("utterance_id",))
async def append_transcript(context: Context, data: Transcript) -> None:
    text = data.content.strip()
    if not text:
        raise RequestError(msg("request.invalid"))
    live_sessions.track(context.websocket, data.live_session_id)
    if not live_sessions.is_new_utterance(data.live_session_id, data.utterance_id):
        return

    session_id = state.active_session_id
    message_id: int | None = None
    if session_id is not None:
        metadata = [{"kind": "live_interrupted"}] if data.interrupted else None
        message_id = await asyncio.to_thread(SessionManager.add_message, session_id, data.role, text, metadata)
        if data.role == "user":
            await asyncio.to_thread(SessionManager.set_title_from_first_user_message, session_id, text)
    await context.broadcast(
        f"message.{data.role}",
        content=text,
        source="live",
        session_id=session_id,
        message_id=message_id,
        utterance_id=data.utterance_id,
        interrupted=data.interrupted,
    )


@router.on(
    "live.tool.execute",
    error_type="live.tool.error",
    correlate=("request_id", "live_session_id", "call_id"),
)
async def execute_tool(context: Context, data: ToolRequest) -> None:
    if tool_registry.get_tool(data.name) is None:
        raise RequestError(msg("live.unknown_tool"))
    live_sessions.track(context.websocket, data.live_session_id)
    manager.spawn(_run_tool(context, data, state.active_session_id))


async def _run_tool(context: Context, data: ToolRequest, session_id: int | None) -> None:
    gateway = live_sessions.gateway(data.live_session_id, data.turn_id, data.user_text)
    call = ToolCall(id=data.call_id, name=data.name, args=data.args)
    if session_id is not None:
        await asyncio.to_thread(
            SessionManager.add_message,
            session_id,
            "assistant",
            "",
            [{"id": call.id, "name": call.name, "args": call.args}],
        )
    try:
        result = await gateway.execute(call)
    except Exception:
        logger.exception("Canlı oturum aracı çalıştırılamadı: %s", call.name)
        result = msg("live.tool_failed")
    if session_id is not None:
        await asyncio.to_thread(
            SessionManager.add_message,
            session_id,
            "system",
            result,
            [{"tool_call_id": call.id, "name": call.name, "kind": "result"}],
        )
    try:
        await context.reply("live.tool.result", name=call.name, result=with_guidance(call.name, call.args, result))
    except Exception:  # noqa: BLE001 - the renderer may have closed during a slow tool
        logger.warning("Canlı araç sonucu arayüze iletilemedi: %s", call.name)


def with_guidance(name: str, args: dict[str, Any], result: str) -> str:
    """Tell the live model how to speak about results that need care."""
    if name == "spotify_control" and args.get("action") == "play" and not result.startswith("Hata:"):
        return result + "\nCanlı konuşma notu: Kullanıcıya mikrofonun açık kalmasını isteyip istemediğini bir kez sor."
    if name == "calendar_control" and args.get("action") in {"add", "delete"}:
        return result + "\nCanlı konuşma notu: Takvim sonucunu kısa ve kesin biçimde doğrula."
    return result
