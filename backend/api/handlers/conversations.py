"""Starting conversations and browsing the saved ones."""

from __future__ import annotations

import asyncio
from typing import Annotated

from pydantic import Field

from api.protocol import Context, Request, RequestError, Router
from api.runtime import state
from core.bus import bus
from core.messages import msg
from memory.sessions import SessionManager, export_session, rename_session, search_sessions

router = Router(error_type="conversation.history.error")

SessionId = Annotated[int, Field(gt=0)]


class HistoryList(Request):
    limit: Annotated[int, Field(ge=1, le=100)] = 30


class SessionRequest(Request):
    session_id: SessionId


class HistorySearch(Request):
    query: Annotated[str, Field(min_length=1, max_length=200)]


class SessionRename(SessionRequest):
    title: Annotated[str, Field(min_length=1, max_length=200)]


@router.on("conversation.new")
async def start_conversation(_context: Context, data: Request) -> None:
    bus.emit("conversation.new", request_id=data.request_id)


@router.on("conversation.resume")
async def resume_conversation(_context: Context, data: SessionRequest) -> None:
    bus.emit("conversation.resume", request_id=data.request_id, session_id=data.session_id)


@router.on("conversation.temporary")
async def start_temporary(_context: Context, data: Request) -> None:
    bus.emit("conversation.temporary", request_id=data.request_id)


@router.on("conversation.history.list")
async def list_history(context: Context, data: HistoryList) -> None:
    sessions = await asyncio.to_thread(SessionManager.list_sessions, data.limit)
    for session in sessions:
        session["is_active"] = session["id"] == state.active_session_id
    await context.reply(
        "conversation.history.list.result",
        active_session_id=state.active_session_id,
        sessions=sessions,
    )


@router.on("conversation.history.get")
async def get_history(context: Context, data: SessionRequest) -> None:
    session = await asyncio.to_thread(SessionManager.get_session, data.session_id)
    if session is None:
        raise RequestError(msg("conversation.not_found"))
    messages = await asyncio.to_thread(SessionManager.get_session_messages, data.session_id)
    session["is_active"] = data.session_id == state.active_session_id
    await context.reply(
        "conversation.history.get.result",
        active_session_id=state.active_session_id,
        session=session,
        messages=messages,
    )


@router.on("conversation.history.search")
async def search_history(context: Context, data: HistorySearch) -> None:
    sessions = await asyncio.to_thread(search_sessions, data.query)
    for session in sessions:
        session["is_active"] = session["id"] == state.active_session_id
    await context.reply("conversation.history.search.result", query=data.query, sessions=sessions)


@router.on("conversation.history.rename")
async def rename_history(context: Context, data: SessionRename) -> None:
    title = await asyncio.to_thread(rename_session, data.session_id, data.title)
    if title is None:
        raise RequestError(msg("conversation.not_found"))
    await context.reply("conversation.history.rename.result", session_id=data.session_id, title=title)


@router.on("conversation.history.export")
async def export_history(context: Context, data: SessionRequest) -> None:
    exported = await asyncio.to_thread(export_session, data.session_id)
    if exported is None:
        raise RequestError(msg("conversation.not_found"))
    await context.reply("conversation.history.export.result", filename=exported[0], content=exported[1])


@router.on("conversation.history.delete")
async def delete_history(context: Context, data: SessionRequest) -> None:
    if data.session_id == state.active_session_id:
        raise RequestError(msg("conversation.active"))
    if not await asyncio.to_thread(SessionManager.delete_session, data.session_id):
        raise RequestError(msg("conversation.not_found"))
    await context.reply("conversation.history.delete.result", session_id=data.session_id)


@router.on("conversation.history.clear")
async def clear_history(context: Context, data: Request) -> None:
    deleted = await asyncio.to_thread(SessionManager.delete_completed_sessions)
    await context.reply("conversation.history.clear.result", deleted_count=deleted)
