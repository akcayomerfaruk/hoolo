"""Offline speech to text with a Vosk model stored on this computer."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from core.audio import SAMPLE_RATE, record_utterance
from core.messages import msg
from providers import register_provider
from providers.base import ProviderError, STTNoInput, STTProvider

logger = logging.getLogger(__name__)


@register_provider("stt", "vosk")
class VoskSTT(STTProvider):
    name = "vosk"

    def __init__(
        self,
        model_path: str,
        recorder: Callable[[threading.Event], bytes] = record_utterance,
    ) -> None:
        self._model_path = Path(model_path)
        self._recorder = recorder
        self._model: Any = None
        self._capture_stop = threading.Event()

    def _load_model(self) -> Any:
        """Load on first use, so a missing model never blocks the rest of Hoolo."""
        if self._model is None:
            if not self._model_path.is_dir():
                raise ProviderError(msg("speech.model_missing"), code="model_not_found")
            try:
                from vosk import Model, SetLogLevel

                SetLogLevel(-1)
                self._model = Model(str(self._model_path))
            except Exception as exc:
                logger.exception("Vosk modeli yüklenemedi: %s", self._model_path)
                raise ProviderError(msg("speech.model_broken"), code="model_not_found") from exc
        return self._model

    def recognize(self, pcm: bytes) -> str:
        from vosk import KaldiRecognizer

        recognizer = KaldiRecognizer(self._load_model(), SAMPLE_RATE)
        parts: list[str] = []
        for start in range(0, len(pcm), 8_000):
            if recognizer.AcceptWaveform(pcm[start : start + 8_000]):
                parts.append(json.loads(recognizer.Result()).get("text", ""))
        parts.append(json.loads(recognizer.FinalResult()).get("text", ""))
        text = " ".join(part for part in parts if part).strip()
        if not text:
            raise STTNoInput("unrecognized")
        return text

    async def prepare(self) -> None:
        await asyncio.to_thread(self._load_model)

    async def transcribe(self, pcm: bytes) -> str:
        return await asyncio.to_thread(self.recognize, pcm)

    def _listen(self) -> str:
        self._load_model()
        return self.recognize(self._recorder(self._capture_stop))

    async def listen_once(self) -> str | None:
        self._capture_stop.clear()
        return await asyncio.to_thread(self._listen)

    def request_stop(self) -> None:
        self._capture_stop.set()

    async def stop(self) -> None:
        self._capture_stop.set()
