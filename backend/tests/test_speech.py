from __future__ import annotations

import array
import asyncio
import hashlib
import io
import math
import os
import threading
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from core import speech_models
from core.audio import FRAME_SAMPLES, SAMPLE_RATE, UtteranceRecorder, pcm_to_wav
from core.messages import set_language
from core.speech_models import SpeechModel, SpeechModelError, SpeechModelStore
from core.speech_text import speakable_text
from providers.base import ProviderError, STTNoInput
from providers.stt.gemini_provider import NO_SPEECH, GeminiSTT
from providers.stt.vosk_provider import VoskSTT
from providers.tts.windows_provider import WindowsTTS, choose_voice, list_voices


def tone(level: int, seconds: float) -> list[bytes]:
    frame = array.array("h", [round(level * math.sin(index / 5)) for index in range(FRAME_SAMPLES)]).tobytes()
    return [frame] * round(seconds * SAMPLE_RATE / FRAME_SAMPLES)


def source(*parts: list[bytes]):
    frames = iter([frame for part in parts for frame in part])
    return lambda: next(frames, b"")


def seconds_of(pcm: bytes) -> float:
    return len(pcm) / 2 / SAMPLE_RATE


class TestRecorder:
    def test_records_speech_with_a_short_lead_in_and_stops_after_the_pause(self) -> None:
        read = source(tone(40, 1.0), tone(6000, 2.0), tone(40, 5.0))
        recorded = UtteranceRecorder().record(read, threading.Event())
        assert 3.2 < seconds_of(recorded) < 4.0

    def test_short_pauses_do_not_split_a_sentence(self) -> None:
        read = source(tone(40, 0.5), tone(6000, 1.0), tone(40, 0.8), tone(6000, 1.0), tone(40, 3.0))
        assert seconds_of(UtteranceRecorder().record(read, threading.Event())) > 4.0

    def test_silence_and_steady_noise_are_not_speech(self) -> None:
        for level in (30, 900):
            with pytest.raises(STTNoInput) as caught:
                UtteranceRecorder(start_timeout=2).record(source(tone(level, 6)), threading.Event())
            assert caught.value.reason == "silence"

    def test_speech_is_found_above_steady_noise(self) -> None:
        read = source(tone(500, 1.5), tone(7000, 1.0), tone(500, 3.0))
        assert seconds_of(UtteranceRecorder().record(read, threading.Event())) > 1.0

    def test_stop_keeps_what_was_already_said(self) -> None:
        stop = threading.Event()
        frames = iter(tone(6000, 10))
        count = 0

        def read() -> bytes:
            nonlocal count
            count += 1
            if count == 50:
                stop.set()
            return next(frames)

        assert 1.0 < seconds_of(UtteranceRecorder().record(read, stop)) < 1.7


class FakeGemini:
    def __init__(self, *answers: object) -> None:
        self.answers = list(answers)
        self.models_used: list[str] = []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self._generate))

    async def _generate(self, *, model: str, contents: list[object]) -> object:
        self.models_used.append(model)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(text=answer)


def gemini_stt(client: FakeGemini) -> GeminiSTT:
    return GeminiSTT(models=["first", "second"], client=client, recorder=lambda stop: b"\0\0" * 1600)


class TestGeminiTranscription:
    def test_moves_to_the_next_model_when_a_quota_is_used_up(self) -> None:
        client = FakeGemini(RuntimeError("429 RESOURCE_EXHAUSTED"), " Merhaba dünya. ")
        assert asyncio.run(gemini_stt(client).listen_once()) == "Merhaba dünya."
        assert client.models_used == ["first", "second"]

    def test_reports_silence_and_a_rejected_key(self) -> None:
        with pytest.raises(STTNoInput):
            asyncio.run(gemini_stt(FakeGemini(NO_SPEECH)).listen_once())
        with pytest.raises(ProviderError) as caught:
            asyncio.run(gemini_stt(FakeGemini(RuntimeError("API key not valid"))).listen_once())
        assert caught.value.code == "authentication_failed"

    def test_without_a_key_the_microphone_is_not_opened(self) -> None:
        provider = GeminiSTT(recorder=lambda stop: pytest.fail("microphone was opened"))
        with pytest.raises(ProviderError) as caught:
            asyncio.run(provider.listen_once())
        assert caught.value.code == "not_configured"


def model_archive(folder: str = "tiny", extra: str | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr(f"{folder}/am/final.mdl", b"model")
        if extra:
            bundle.writestr(extra, b"outside")
    return buffer.getvalue()


def store_with(
    monkeypatch: pytest.MonkeyPatch, root: Path, served: bytes, expected: bytes | None = None
) -> SpeechModelStore:
    checksum = hashlib.sha256(expected or served).hexdigest()
    monkeypatch.setitem(speech_models.MODELS, "tr", SpeechModel("tr", "tiny", len(expected or served), checksum))
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=served))
    return SpeechModelStore(root, client_factory=lambda: httpx.Client(transport=transport))


class TestSpeechModels:
    def test_download_reports_progress_and_can_be_deleted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        store = store_with(monkeypatch, tmp_path, model_archive())
        progress: list[int] = []
        path = store.download("tr", lambda received, total: progress.append(received * 100 // total))
        assert (path / "am" / "final.mdl").read_bytes() == b"model"
        assert progress[-1] == 100
        assert [item.name for item in tmp_path.iterdir()] == ["vosk-tr"]
        assert store.delete("tr") and not store.delete("tr")

    @pytest.mark.parametrize("served", [b"tampered", model_archive() + b"more"])
    def test_unexpected_content_is_rejected_and_removed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, served: bytes
    ) -> None:
        store = store_with(monkeypatch, tmp_path, served, expected=model_archive())
        with pytest.raises(SpeechModelError):
            store.download("tr", lambda *_: None)
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize("name", ["../outside.txt", "tiny/../../outside.txt", "C:/outside.txt"])
    def test_archives_cannot_write_outside_their_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        root = tmp_path / "models"
        store = store_with(monkeypatch, root, model_archive(extra=name))
        with pytest.raises(SpeechModelError):
            store.download("tr", lambda *_: None)
        assert list(root.iterdir()) == []
        assert not (tmp_path / "outside.txt").exists()


def test_a_turkish_voice_says_the_name_as_it_is_meant() -> None:
    set_language("tr")
    assert speakable_text("Merhaba, ben Hoolo. Hoolo’ya sor.") == "Merhaba, ben Hulo. Hulo’ya sor."
    set_language("en")
    try:
        assert speakable_text("Hello, I am Hoolo.") == "Hello, I am Hoolo."
    finally:
        set_language("tr")


def test_markdown_becomes_natural_speech() -> None:
    answer = (
        "## Plan\n- **Toplantı** 10:00\n- [Belge](https://example.com/x)\n\n```py\nprint(1)\n```\nBitti. https://a.b/c"
    )
    assert speakable_text(answer) == "Plan\nToplantı 10:00\nBelge\nBitti."
    assert len(speakable_text("Bir cümle. " * 1000)) <= 3000


def test_voice_choice_follows_the_language_when_the_saved_voice_is_gone() -> None:
    voices = [{"id": "a", "name": "A", "language": "en-US"}, {"id": "b", "name": "B", "language": "tr-TR"}]
    assert choose_voice(voices, "a", "tr") == "a"
    assert choose_voice(voices, "removed", "tr") == "b"
    assert choose_voice(voices[:1], "", "tr") is None


@pytest.mark.skipif(not any(voice["language"].startswith("tr") for voice in list_voices()), reason="no Turkish voice")
def test_windows_voice_produces_audio_without_playing_it() -> None:
    played: list[bytes] = []
    asyncio.run(WindowsTTS(player=lambda data, stop: played.append(data)).speak("Merhaba, nasılsın?"))
    with wave.open(io.BytesIO(played[0])) as reader:
        assert reader.getnframes() / reader.getframerate() > 0.8


@pytest.mark.skipif("HOOLO_TEST_VOSK_TR" not in os.environ, reason="needs a downloaded model")
def test_offline_recognition_understands_the_windows_voice() -> None:
    import audioop

    speech = asyncio.run(WindowsTTS().synthesize("yarın sabah toplantı var"))
    with wave.open(io.BytesIO(speech)) as reader:
        pcm, _ = audioop.ratecv(
            reader.readframes(reader.getnframes()),
            reader.getsampwidth(),
            reader.getnchannels(),
            reader.getframerate(),
            SAMPLE_RATE,
            None,
        )
    provider = VoskSTT(os.environ["HOOLO_TEST_VOSK_TR"], recorder=lambda stop: pcm)
    text = asyncio.run(provider.listen_once())
    print("recognized:", text)  # noqa: T201
    assert text and {"yarın", "sabah", "toplantı"} & set(text.split())


def test_wav_header_matches_the_recording() -> None:
    with wave.open(io.BytesIO(pcm_to_wav(b"\0\0" * SAMPLE_RATE))) as reader:
        assert (reader.getframerate(), reader.getnchannels(), reader.getnframes()) == (SAMPLE_RATE, 1, SAMPLE_RATE)
