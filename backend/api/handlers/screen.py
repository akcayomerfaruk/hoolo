"""What the companion in the corner needs from the screen."""

from __future__ import annotations

import asyncio
import logging

from api.connection import manager
from api.protocol import Context, Request, RequestError, Router
from config.settings import Settings
from core.messages import msg, text
from desktop import DesktopError
from desktop.pointer import last_pointed, read_pointed
from desktop.sight import is_full_screen, sight
from documents.library import document_library

logger = logging.getLogger(__name__)

router = Router(error_type="screen.error")


class PointedRequest(Request):
    # A click on the companion leaves the mouse there; then only the selection counts.
    with_word: bool = True


class FrameRequest(Request):
    first: bool = False


def _allowed_settings() -> Settings:
    settings = Settings.load()
    if settings.screen_capture_policy == "deny":
        raise RequestError(msg("screen.denied"))
    return settings


@router.on("screen.pointed")
async def pointed(context: Context, data: PointedRequest) -> None:
    settings = _allowed_settings()
    # Reading takes up to seconds; the chat must stay responsive meanwhile.
    manager.spawn(_send_pointed(context, settings.private_apps, data.with_word))


async def _send_pointed(context: Context, private: str, with_word: bool) -> None:
    try:
        found = await read_pointed(private, with_word=with_word)
    except DesktopError as exc:
        await context.reply("screen.error", message=str(exc))
        return
    except Exception:
        logger.exception("İşaret edilen yazı okunamadı.")
        await context.reply("screen.error", message=msg("request.failed"))
        return
    if not found.term:
        await context.reply("screen.pointed.result", id=None, term="", sentence="", source="")
        return
    last_pointed.remember(found)
    content = "\n".join(
        f"{name}: {value}"
        for name, value in (
            ("Kullanıcının işaret ettiği yazı", found.term),
            ("Geçtiği cümle", found.sentence),
            ("Yer", found.source),
        )
        if value
    )
    short = found.term if len(found.term) <= 60 else f"{found.term[:57]}…"
    document = document_library.add_text(f"“{short}”", content)
    await context.reply(
        "screen.pointed.result", id=document.id, term=found.term, sentence=found.sentence, source=found.source
    )


@router.on("screen.frame")
async def frame(context: Context, data: FrameRequest) -> None:
    settings = _allowed_settings()
    if data.first:
        sight.reset()
    try:
        picture = await asyncio.to_thread(sight.look, settings.private_apps)
    except (DesktopError, OSError) as exc:
        raise RequestError(text("Ekran görüntüsü alınamadı.", "The screen could not be captured.")) from exc
    await context.reply("screen.frame.result", frame=picture.public() if picture else None)


@router.on("screen.full")
async def full_screen(context: Context, data: Request) -> None:
    await context.reply("screen.full.result", full=await asyncio.to_thread(is_full_screen))
