"""Documents, backups, removal of all data and the check for a new version."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from api.protocol import Context, Identifier, Request, RequestError, Router
from config.settings import CONFIG_DIR, ENV_PATH, Settings
from core.messages import text
from core.version import VERSION, UpdateCheckFailed, check_for_update
from documents.library import document_library
from memory import maintenance

documents_router = Router(error_type="documents.error")
data_router = Router(error_type="data.error")
update_router = Router(error_type="update.error")

FilePath = Annotated[str, Field(min_length=3, max_length=1000)]


class FileRequest(Request):
    path: FilePath


class DocumentTarget(Request):
    document_id: Identifier


class EraseRequest(Request):
    confirmation: Literal["ERASE"]


def _absolute(value: str) -> Path:
    path = Path(value)
    # A network address could send the Windows sign-in to another computer.
    if not path.is_absolute() or value.startswith(("\\\\", "//")):
        raise RequestError(text("Dosya yolu geçersiz.", "The file path is not valid."))
    return path


@documents_router.on("documents.add", slow=True)
async def add_document(context: Context, data: FileRequest) -> None:
    document = await document_library.add(_absolute(data.path))
    await context.reply("documents.add.result", document=document.public())


@documents_router.on("documents.remove")
async def remove_document(context: Context, data: DocumentTarget) -> None:
    document_library.remove(data.document_id)
    await context.reply("documents.remove.result", document_id=data.document_id)


@data_router.on("data.summary", slow=True)
async def summarize(context: Context, data: Request) -> None:
    sizes = await asyncio.to_thread(maintenance.storage_summary, CONFIG_DIR, Settings.load().db_path)
    await context.reply("data.summary.result", folder=str(CONFIG_DIR), version=VERSION, **sizes)


@data_router.on("data.export", slow=True)
async def export(context: Context, data: FileRequest) -> None:
    target = await asyncio.to_thread(
        maintenance.export_backup, _absolute(data.path), Settings.load().db_path, ENV_PATH, VERSION
    )
    await context.reply("data.export.result", path=str(target))


@data_router.on("data.restore")
async def restore(context: Context, data: FileRequest) -> None:
    details = await asyncio.to_thread(maintenance.prepare_restore, _absolute(data.path), CONFIG_DIR)
    await context.reply("data.restore.ready", **details)


@data_router.on("data.erase")
async def erase(context: Context, data: EraseRequest) -> None:
    await asyncio.to_thread(maintenance.prepare_erase, CONFIG_DIR)
    await context.reply("data.erase.ready")


@update_router.on("update.check", slow=True)
async def check_update(context: Context, data: Request) -> None:
    try:
        await context.reply("update.check.result", **await check_for_update())
    except UpdateCheckFailed as exc:
        raise RequestError(str(exc)) from exc


router = Router().include(documents_router, data_router, update_router)
