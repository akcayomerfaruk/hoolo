"""What any program is playing right now, and its buttons. Windows knows this for every player."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import logging
import re
from typing import Any

from PIL import Image

from core.folding import fold
from desktop.pointer import program_name
from desktop.privacy import private_names
from desktop.system import press_media_key

logger = logging.getLogger(__name__)

ACTIONS = ("play_pause", "next", "previous", "stop")
_TIMEOUT = 3.0
_PICTURE_SIDE = 160
_MAX_PICTURE_BYTES = 4_000_000
_PLAYING = 4


async def _session() -> Any:
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

    return (await Manager.request_async()).get_current_session()


def app_label(identifier: str) -> str:
    """ "Spotify.exe" and "SpotifyAB.SpotifyMusic_zpdn!Spotify" are both Spotify."""
    name = re.sub(r"\.exe$", "", identifier.split("!")[-1] if "!" in identifier else identifier, flags=re.IGNORECASE)
    if re.fullmatch(r"\w+(\.\w+){2,}", name):  # com.company.program
        name = name.rsplit(".", 1)[-1]
    # Some browsers only leave a number.
    return "" if re.fullmatch(r"[0-9A-F]{8,}|App", name) else program_name(name)


async def _picture(reference: Any) -> str | None:
    from winrt.windows.storage.streams import DataReader

    stream = await reference.open_read_async()
    size = int(stream.size)
    if not 0 < size <= _MAX_PICTURE_BYTES:
        return None
    reader = DataReader(stream.get_input_stream_at(0))
    await reader.load_async(size)
    data = bytearray(size)
    reader.read_bytes(data)
    return await asyncio.to_thread(_shrink, bytes(data))


def _shrink(data: bytes) -> str:
    picture = Image.open(io.BytesIO(data)).convert("RGB")
    picture.thumbnail((_PICTURE_SIDE, _PICTURE_SIDE))
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=82)
    return f"data:image/jpeg;base64,{base64.b64encode(buffer.getvalue()).decode()}"


async def _read(private: str, known: str) -> dict[str, Any] | None:
    session = await _session()
    if session is None:
        return None
    details = await session.try_get_media_properties_async()
    app = app_label(session.source_app_user_model_id or "")
    title, artist = (details.title or "").strip(), (details.artist or "").strip()
    seen = fold(f"{app}\n{title}\n{artist}")
    if not title or any(name in seen for name in private_names(private)):
        return None
    playback = session.get_playback_info()
    controls = playback.controls
    key = hashlib.sha256(f"{app}\n{title}\n{artist}\n{details.album_title}".encode()).hexdigest()[:16]
    playing: dict[str, Any] = {
        "key": key,
        "title": title[:200],
        "artist": artist[:200],
        "app": app,
        "playing": int(playback.playback_status) == _PLAYING,
        "can_next": bool(controls.is_next_enabled),
        "can_previous": bool(controls.is_previous_enabled),
    }
    if key != known:
        # The cover is sent once per track.
        try:
            playing["picture"] = await _picture(details.thumbnail) if details.thumbnail else None
        except (OSError, ValueError) as exc:
            logger.debug("Kapak resmi okunamadı: %s", exc)
            playing["picture"] = None
    return playing


async def now_playing(private: str = "", known: str = "") -> dict[str, Any] | None:
    """None when nothing plays, the program is private, or Windows does not answer in time."""
    try:
        return await asyncio.wait_for(_read(private, known), _TIMEOUT)
    except (OSError, ImportError, TimeoutError) as exc:
        logger.debug("Çalan medya okunamadı: %s", exc)
        return None


async def control(action: str) -> None:
    """Ask the player itself; the media key is for players Windows does not know."""
    try:
        session = await asyncio.wait_for(_session(), _TIMEOUT)
        if session is not None:
            command = {
                "play_pause": session.try_toggle_play_pause_async,
                "next": session.try_skip_next_async,
                "previous": session.try_skip_previous_async,
                "stop": session.try_stop_async,
            }[action]
            if await asyncio.wait_for(command(), _TIMEOUT):
                return
    except (OSError, ImportError, TimeoutError) as exc:
        logger.debug("Oynatıcı yanıt vermedi: %s", exc)
    press_media_key(action)
