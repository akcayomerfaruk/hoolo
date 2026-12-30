from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from providers.base import LLMProvider, LLMResponse, OnText, STTProvider, TTSProvider


class ScriptedLLM(LLMProvider):
    name = "mock_llm"
    context_limit = 4_096

    def __init__(self, responses: Iterable[LLMResponse]) -> None:
        self.responses = deque(responses)
        self.requests: list[dict] = []

    async def chat(
        self, system_prompt: str, messages: list[dict], tools: list[dict], on_text: OnText | None = None
    ) -> LLMResponse:
        self.requests.append({"system_prompt": system_prompt, "messages": list(messages), "tools": list(tools)})
        if not self.responses:
            raise AssertionError("ScriptedLLM için yanıt kalmadı.")
        return self.responses.popleft()


class QueueSTT(STTProvider):
    name = "mock_stt"

    def __init__(self, values: Iterable[str | None] = ()) -> None:
        self.values = deque(values)
        self.stopped = False

    async def listen_once(self) -> str | None:
        return self.values.popleft() if self.values else None

    async def stop(self) -> None:
        self.stopped = True


class RecordingTTS(TTSProvider):
    name = "mock_tts"

    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.stop_count = 0

    async def speak(self, text: str) -> None:
        self.spoken.append(text)

    async def stop(self) -> None:
        self.stop_count += 1
