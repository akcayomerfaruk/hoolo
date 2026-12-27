"""Speech with the voices that ship with Windows: free, private and offline."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from typing import Any

from core.audio import play_wav
from core.messages import msg
from core.speech_text import speakable_text
from providers import register_provider
from providers.base import ProviderError, TTSProvider

logger = logging.getLogger(__name__)


def list_voices() -> list[dict[str, str]]:
    try:
        from winrt.windows.media.speechsynthesis import SpeechSynthesizer
    except ImportError:
        return []
    return [
        {"id": voice.id, "name": voice.display_name, "language": voice.language}
        for voice in SpeechSynthesizer.all_voices
    ]


def choose_voice(voices: list[dict[str, str]], preferred: str, language: str) -> str | None:
    """The chosen voice if it still exists, else the first one for the language."""
    if any(voice["id"] == preferred for voice in voices):
        return preferred
    matching = (voice["id"] for voice in voices if voice["language"].lower().startswith(language))
    return next(matching, None)


@register_provider("tts", "windows")
class WindowsTTS(TTSProvider):
    name = "windows"

    def __init__(
        self,
        voice_id: str = "",
        language: str = "tr",
        player: Callable[[bytes, threading.Event], None] = play_wav,
    ) -> None:
        self._voice_id = voice_id
        self._language = language
        self._player = player
        self._stop = threading.Event()

    async def synthesize(self, text: str) -> bytes:
        from winrt.windows.media.speechsynthesis import SpeechSynthesizer
        from winrt.windows.storage.streams import Buffer, InputStreamOptions

        synthesizer: Any = SpeechSynthesizer()
        chosen = choose_voice(list_voices(), self._voice_id, self._language)
        if chosen is None:
            raise ProviderError(msg("speech.no_voice"), code="voice_unavailable")
        synthesizer.voice = next(voice for voice in SpeechSynthesizer.all_voices if voice.id == chosen)
        stream = await synthesizer.synthesize_text_to_stream_async(text)
        buffer = Buffer(stream.size)
        await stream.read_async(buffer, stream.size, InputStreamOptions.READ_AHEAD)
        return bytes(memoryview(buffer))

    async def speak(self, text: str) -> None:
        spoken = speakable_text(text)
        if not spoken:
            return
        self._stop.clear()
        try:
            audio = await self.synthesize(spoken)
            await asyncio.to_thread(self._player, audio, self._stop)
        except ProviderError:
            raise
        except Exception as exc:
            logger.exception("Windows sesiyle seslendirme başarısız oldu.")
            raise ProviderError(msg("speech.playback"), code="playback_failed") from exc

    async def stop(self) -> None:
        self._stop.set()
