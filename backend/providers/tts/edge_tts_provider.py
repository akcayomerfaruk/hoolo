"""Optional voice that uses Microsoft Edge's read-aloud connection.

It needs the ``edge-voice`` extra and is not part of the packaged application: the
connection is unofficial and the libraries use a license that packaging must respect.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import tempfile
from pathlib import Path

import edge_tts
import pygame

from core.messages import msg
from core.speech_text import speakable_text
from providers import register_provider
from providers.base import ProviderError, TTSProvider

logger = logging.getLogger(__name__)


@register_provider("tts", "edge_tts")
class EdgeTTSProvider(TTSProvider):
    name = "edge_tts"

    def __init__(self, voice: str = "tr-TR-EmelNeural") -> None:
        self.voice = voice
        self._stop_event = asyncio.Event()

    async def speak(self, text: str) -> None:
        spoken = speakable_text(text)
        if not spoken:
            return
        self._stop_event.clear()
        with tempfile.TemporaryDirectory(prefix="hoolo-voice-", ignore_cleanup_errors=True) as folder:
            path = Path(folder) / "speech.mp3"
            try:
                await edge_tts.Communicate(spoken, self.voice).save(str(path))
                if not pygame.mixer.get_init():
                    pygame.mixer.init()
                pygame.mixer.music.load(str(path))
                pygame.mixer.music.play()
                # pygame reports the end of playback only when asked.
                while pygame.mixer.music.get_busy() and not self._stop_event.is_set():  # noqa: ASYNC110
                    await asyncio.sleep(0.05)
            except Exception as exc:
                logger.exception("Edge sesiyle seslendirme başarısız oldu.")
                raise ProviderError(msg("speech.playback"), code="playback_failed") from exc
            finally:
                with contextlib.suppress(pygame.error):
                    pygame.mixer.music.stop()
                    pygame.mixer.music.unload()

    async def stop(self) -> None:
        self._stop_event.set()
