"""Meeting and lecture notes: the page sends the sound, the text appears in a note."""

from __future__ import annotations

import base64
import binascii
import logging
from typing import Annotated, Any

from pydantic import Field

from api.connection import manager
from api.protocol import Context, Identifier, Request, RequestError, Router
from config.settings import Settings
from core.messages import msg, register
from core.recording import Recording, refuse_second
from providers.base import ProviderError
from providers.factory import create_stt

logger = logging.getLogger(__name__)

router = Router(error_type="recording.error")

register(
    {
        "recording.running": ("Zaten bir kayıt sürüyor.", "A recording is already running."),
        "recording.gone": ("Bu kayıt bitti.", "This recording has ended."),
    }
)


class RecordingStart(Request):
    title: Annotated[str, Field(max_length=200)] = ""


class RecordingSound(Request):
    recording_id: Identifier
    # Raw 16-bit sound at 16 kHz; a few seconds at a time.
    sound: Annotated[str, Field(max_length=240_000)]


class RecordingTarget(Request):
    recording_id: Identifier


class _Current:
    recording: Recording | None = None


current = _Current()


async def _tell(event: str, **payload: Any) -> None:
    await manager.broadcast({"type": event, "payload": payload})


@router.on("recording.start")
async def start(context: Context, data: RecordingStart) -> None:
    refuse_second(current.recording)
    provider = create_stt(Settings.load())
    try:
        await provider.prepare()
    except ProviderError as exc:
        raise RequestError(str(exc)) from exc
    recording = Recording(provider.transcribe, _tell, data.title)
    current.recording = recording
    await recording.begin()
    manager.spawn(_run(recording))
    await context.reply("recording.start.result", recording=recording.public())


async def _run(recording: Recording) -> None:
    try:
        await recording.run()
    except Exception:
        logger.exception("Kayıt tamamlanamadı.")
        recording.state = "done"
        recording.problem = msg("request.failed")
        await _tell("recording.done", recording=recording.public(), tasks=[])


def _find(recording_id: str) -> Recording:
    recording = current.recording
    if recording is None or recording.id != recording_id or recording.state == "done":
        raise RequestError(msg("recording.gone"))
    return recording


@router.on("recording.sound")
async def sound(context: Context, data: RecordingSound) -> None:
    recording = _find(data.recording_id)
    try:
        taken = await recording.add(base64.b64decode(data.sound, validate=True))
    except (binascii.Error, ValueError) as exc:
        raise RequestError(msg("request.invalid")) from exc
    if not taken:
        raise RequestError(msg("recording.gone"))
    await context.reply("recording.sound.result", recording=recording.public())


@router.on("recording.stop")
async def stop(context: Context, data: RecordingTarget) -> None:
    recording = _find(data.recording_id)
    recording.stop()
    await context.reply("recording.stop.result", recording=recording.public())
