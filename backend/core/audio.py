"""Microphone capture and interruptible playback shared by speech providers."""

from __future__ import annotations

import array
import contextlib
import io
import logging
import math
import threading
import time
import wave
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from providers.base import ProviderError, STTNoInput

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
FRAME_SAMPLES = 480  # 30 ms
FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE

FrameSource = Callable[[], bytes]


def rms(frame: bytes) -> float:
    samples = array.array("h", frame)
    return math.sqrt(sum(sample * sample for sample in samples) / len(samples)) if samples else 0.0


def pcm_to_wav(pcm: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(pcm)
    return buffer.getvalue()


class UtteranceRecorder:
    """Records one utterance: waits for speech, then stops after a pause.

    The speech threshold follows the room. The quietest recent frames describe the
    background, so a fan or a noisy microphone does not count as speech.
    """

    def __init__(
        self,
        *,
        start_timeout: float = 8.0,
        pause: float = 1.4,
        max_seconds: float = 60.0,
        minimum_threshold: float = 220.0,
    ) -> None:
        self._start_timeout = start_timeout
        self._pause = pause
        self._max_seconds = max_seconds
        self._minimum_threshold = minimum_threshold

    def record(self, read_frame: FrameSource, stop: threading.Event) -> bytes:
        lead_in: deque[bytes] = deque(maxlen=round(0.4 / FRAME_SECONDS))
        levels: deque[float] = deque(maxlen=round(1.5 / FRAME_SECONDS))
        spoken: list[bytes] = []
        elapsed = quiet = 0.0
        loud_frames = 0

        while not stop.is_set() and elapsed < self._max_seconds:
            frame = read_frame()
            if not frame:
                break
            elapsed += FRAME_SECONDS
            level = rms(frame)
            levels.append(level)
            is_loud = level > self._threshold(levels)

            if spoken:
                spoken.append(frame)
                quiet = 0.0 if is_loud else quiet + FRAME_SECONDS
                if quiet >= self._pause:
                    break
                continue

            lead_in.append(frame)
            loud_frames = loud_frames + 1 if is_loud else 0
            if loud_frames >= 3:
                spoken.extend(lead_in)
            elif elapsed >= self._start_timeout:
                break

        if not spoken:
            raise STTNoInput("silence")
        return b"".join(spoken)

    def _threshold(self, levels: deque[float]) -> float:
        background = sorted(levels)[len(levels) // 5]
        return max(self._minimum_threshold, min(background * 2.5, 2_500.0))


@contextmanager
def microphone() -> Iterator[FrameSource]:
    """Open the default input device for as long as one utterance takes."""
    try:
        import pyaudio
    except ImportError as exc:
        raise _microphone_error() from exc

    audio = pyaudio.PyAudio()
    stream: Any = None
    try:
        try:
            stream = audio.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=SAMPLE_RATE,
                input=True,
                frames_per_buffer=FRAME_SAMPLES,
            )
        except OSError as exc:
            raise _microphone_error() from exc

        def read_frame() -> bytes:
            try:
                return bytes(stream.read(FRAME_SAMPLES, exception_on_overflow=False))
            except OSError as exc:
                raise _microphone_error() from exc

        yield read_frame
    finally:
        if stream is not None:
            with contextlib.suppress(OSError):
                stream.stop_stream()
                stream.close()
        audio.terminate()


def _microphone_error() -> ProviderError:
    from core.messages import msg

    return ProviderError(msg("speech.microphone"), code="microphone_unavailable")


def record_utterance(stop: threading.Event) -> bytes:
    with microphone() as read_frame:
        return UtteranceRecorder().record(read_frame, stop)


def play_wav(data: bytes, stop: threading.Event) -> None:
    """Play on the default output device; ``stop`` ends playback within ~50 ms."""
    import pyaudio

    with wave.open(io.BytesIO(data), "rb") as reader:
        audio = pyaudio.PyAudio()
        try:
            stream = audio.open(
                format=audio.get_format_from_width(reader.getsampwidth()),
                channels=reader.getnchannels(),
                rate=reader.getframerate(),
                output=True,
            )
            try:
                chunk = max(1, reader.getframerate() // 20)
                while not stop.is_set() and (frames := reader.readframes(chunk)):
                    stream.write(frames)
                if not stop.is_set():
                    # Let the device finish the last buffer before closing it.
                    time.sleep(stream.get_output_latency())
            finally:
                stream.stop_stream()
                stream.close()
        finally:
            audio.terminate()
