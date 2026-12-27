"""Notes and to-dos."""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from pydantic import Field

from api.protocol import Context, Request, RequestError, Router
from core.messages import msg
from memory import notes

router = Router(error_type="notes.error")

Title = Annotated[str, Field(max_length=200)]
NoteId = Annotated[int, Field(gt=0)]


class NoteCreate(Request):
    kind: Literal["note", "todo"]
    title: Title = ""
    content: str = ""
    due_on: str | None = None


class NoteUpdate(Request):
    note_id: NoteId
    title: Title | None = None
    content: str | None = None
    done: bool | None = None
    pinned: bool | None = None
    due_on: str | None = None


class NoteTarget(Request):
    note_id: NoteId


@router.on("notes.list")
async def list_all(context: Context, data: Request) -> None:
    await context.reply("notes.list.result", notes=await asyncio.to_thread(notes.list_notes))


@router.on("notes.create")
async def create(context: Context, data: NoteCreate) -> None:
    note = await asyncio.to_thread(notes.create_note, data.title, data.content, kind=data.kind, due_on=data.due_on)
    await context.reply("notes.create.result", note=note)
    await context.broadcast("notes.changed", note_id=note["id"])


@router.on("notes.update")
async def update(context: Context, data: NoteUpdate) -> None:
    changes = data.model_dump(exclude={"request_id", "note_id"})
    note = await asyncio.to_thread(lambda: notes.update_note(data.note_id, **changes))
    if note is None:
        raise RequestError(msg("note.not_found"))
    await context.reply("notes.update.result", note=note)
    await context.broadcast("notes.changed", note_id=note["id"])


@router.on("notes.delete")
async def delete(context: Context, data: NoteTarget) -> None:
    if not await asyncio.to_thread(notes.delete_note, data.note_id):
        raise RequestError(msg("note.not_found"))
    await context.reply("notes.delete.result", note_id=data.note_id)
    await context.broadcast("notes.changed", note_id=data.note_id)
