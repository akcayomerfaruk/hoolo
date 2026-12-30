"""Meeting notes: cutting, writing down, summing up, and everything that can go wrong."""

from __future__ import annotations

import array
import asyncio
import base64
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from api.handlers import recording as handler
from api.protocol import RequestError
from core import recording as module
from core.recording import BYTES_PER_SECOND, Recording, clock, is_silent, quietest_cut, read_summary
from memory import notes
from providers.base import ProviderError, STTNoInput

ANSWER = (
    "TITLE: Bütçe toplantısı\nSUMMARY:\n- Bütçe onaylandı.\nTASKS:\n- Ayşe raporu cuma günü gönderecek\n2) Salonu ayır"
)


def tone(seconds: float, loud: int = 4_000) -> bytes:
    count = int(seconds * BYTES_PER_SECOND / 2)
    return array.array("h", (int(loud * math.sin(index * 0.15)) for index in range(count))).tobytes()


class Told:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    async def __call__(self, event: str, **payload: Any) -> None:
        self.events.append((event, payload))

    def last(self, event: str) -> dict[str, Any]:
        return [payload for name, payload in self.events if name == event][-1]


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_RETRY_AFTER", (0.0, 0.0))
    monkeypatch.setattr(module, "PART_SECONDS", 2)
    monkeypatch.setattr(module, "_SEARCH_SECONDS", 1)


def summary(monkeypatch: pytest.MonkeyPatch, answer: str | Exception) -> list[str]:
    asked: list[str] = []

    async def ask(prompt: str, instructions: str = "") -> str:
        asked.append(prompt)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(module, "ask", ask)
    return asked


def hold(
    transcribe: Callable[[bytes], Any],
    pieces: list[bytes],
    title: str = "",
    during: Callable[[int], None] | None = None,
) -> tuple[Recording, Told, dict[str, Any] | None]:
    told = Told()

    async def meeting() -> Recording:
        recording = Recording(transcribe, told, title)
        await recording.begin()
        writing = asyncio.create_task(recording.run())
        for piece in pieces:
            await recording.add(piece)
            await asyncio.sleep(0.05)
        if during:
            during(recording.note_id)
        recording.stop()
        assert not await recording.add(tone(1))
        await writing
        return recording

    recording = asyncio.run(meeting())
    return recording, told, notes.get_note(recording.note_id)


def test_cutting_and_the_clock() -> None:
    sound = tone(3) + bytes(BYTES_PER_SECOND // 2) + tone(0.6)
    cut = quietest_cut(sound)
    assert 3 * BYTES_PER_SECOND <= cut <= 3.5 * BYTES_PER_SECOND and cut % 2 == 0
    assert is_silent(tone(1, 20)) and not is_silent(sound)
    assert (clock(5), clock(605), clock(3_725)) == ("00:05", "10:05", "1:02:05")


def test_the_answer_of_the_ai_is_taken_apart() -> None:
    assert read_summary(ANSWER) == (
        "Bütçe toplantısı",
        "- Bütçe onaylandı.",
        ["Ayşe raporu cuma günü gönderecek", "Salonu ayır"],
    )
    assert read_summary("TITLE: A\nSUMMARY:\n- b\nTASKS:\n- Yok.")[2] == []
    assert read_summary("Başka bir şey") == ("", "Başka bir şey", [])


def test_a_meeting_becomes_a_note(isolated_db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked = summary(monkeypatch, ANSWER)
    heard: list[float] = []

    async def transcribe(sound: bytes) -> str:
        heard.append(len(sound) / BYTES_PER_SECOND)
        return f"bölüm{len(heard)} " + "söz " * 25

    recording, told, note = hold(transcribe, [tone(1)] * 7)
    assert note is not None and len(heard) == 3 and sum(heard) == pytest.approx(7)
    assert note["title"] == "Bütçe toplantısı"
    content = note["content"]
    assert content.startswith("- Bütçe onaylandı.\n\nYapılacaklar\n- Ayşe raporu") and "Kayıt sürüyor" not in content
    assert content.index("Konuşmanın tamamı") < content.index("00:00  bölüm1") < content.index("bölüm2")
    assert "bölüm3" in asked[0]
    done = told.last("recording.done")
    assert done["tasks"] == ["Ayşe raporu cuma günü gönderecek", "Salonu ayır"]
    assert done["recording"]["problem"] == "" and recording.state == "done"


def test_what_the_user_writes_and_names_stays(isolated_db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    summary(monkeypatch, ANSWER)

    async def transcribe(sound: bytes) -> str:
        return "söz " * 60

    def write(note_id: int) -> None:
        note = notes.get_note(note_id) or {}
        notes.update_note(note_id, title="Benim adım", content=note["content"] + "\n\nKENDİ NOTUM")

    _recording, _told, note = hold(transcribe, [tone(1)] * 4, during=write)
    assert note is not None and note["title"] == "Benim adım" and "KENDİ NOTUM" in note["content"]
    _recording, _told, named = hold(transcribe, [tone(1)] * 3, title="Fizik dersi")
    assert named is not None and named["title"] == "Fizik dersi"


def test_a_part_that_fails_does_not_lose_the_others(isolated_db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    summary(monkeypatch, ValueError("AI yok"))
    calls: list[int] = []

    async def transcribe(sound: bytes) -> str:
        calls.append(1)
        if len(calls) <= 3:
            raise ProviderError("Kota doldu", code="quota_exceeded", retryable=True)
        return "iyi " * 50

    _recording, told, note = hold(transcribe, [tone(1)] * 5)
    assert note is not None and "yazıya dökülemedi" in note["content"] and "iyi iyi" in note["content"]
    assert len(calls) == 4 and "AI yok" in told.last("recording.done")["recording"]["problem"]


def test_silence_costs_nothing_and_a_deleted_note_stays_deleted(
    isolated_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = summary(monkeypatch, ANSWER)

    async def nothing(sound: bytes) -> str:
        raise STTNoInput("unrecognized")

    async def never(sound: bytes) -> str:
        raise AssertionError("Silence must not be sent anywhere")

    for transcribe, pieces in ((nothing, [tone(1)] * 2), (never, [bytes(BYTES_PER_SECOND)] * 4)):
        _recording, _told, note = hold(transcribe, pieces)
        assert note is not None and "konuşma duyulmadı" in note["content"]

    async def words(sound: bytes) -> str:
        return "söz " * 60

    _recording, _told, note = hold(words, [tone(1)] * 4, during=lambda note_id: notes.delete_note(note_id) and None)
    assert note is None and asked == []


def test_only_one_recording_and_only_when_it_can_be_written_down(
    isolated_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replies: list[tuple[str, dict[str, Any]]] = []
    told = Told()
    monkeypatch.setattr(handler, "_tell", told)
    monkeypatch.setattr(handler.current, "recording", None)
    summary(monkeypatch, ANSWER)

    class Context:
        async def reply(self, name: str, **payload: Any) -> None:
            replies.append((name, payload))

    class Provider:
        ready = False

        async def prepare(self) -> None:
            if not self.ready:
                raise ProviderError("Anahtar yok", code="not_configured")

        async def transcribe(self, sound: bytes) -> str:
            return "tamam"

    provider = Provider()
    monkeypatch.setattr(handler, "create_stt", lambda _settings: provider)

    async def use() -> None:
        context: Any = Context()
        with pytest.raises(RequestError, match="Anahtar yok"):
            await handler.start(context, handler.RecordingStart(request_id="1"))
        provider.ready = True
        await handler.start(context, handler.RecordingStart(request_id="2", title="Ders"))
        with pytest.raises(ValueError, match="sürüyor"):
            await handler.start(context, handler.RecordingStart(request_id="3"))
        recording_id = replies[-1][1]["recording"]["id"]
        piece = base64.b64encode(tone(1)).decode()
        await handler.sound(context, handler.RecordingSound(request_id="4", recording_id=recording_id, sound=piece))
        assert replies[-1][1]["recording"]["seconds"] == 1
        with pytest.raises(RequestError):
            await handler.sound(context, handler.RecordingSound(request_id="5", recording_id=recording_id, sound="%"))
        await handler.stop(context, handler.RecordingTarget(request_id="6", recording_id=recording_id))
        for _ in range(100):
            if any(name == "recording.done" for name, _payload in told.events):
                break
            await asyncio.sleep(0.02)
        with pytest.raises(RequestError):
            await handler.stop(context, handler.RecordingTarget(request_id="7", recording_id=recording_id))

    asyncio.run(use())
    assert "tamam" in notes.list_notes()[0]["content"]
