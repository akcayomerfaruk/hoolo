"""Answers appear while they are written, and the model is only sent what it can keep in mind."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from google.genai import types

from core.bus import bus
from core.history import History, document_room
from memory import sessions
from providers.base import LLMResponse, OnText, ProviderError, ToolCall
from providers.llm import gemini_flash
from providers.llm.gemini_flash import GeminiFlashProvider
from providers.llm.ollama import OllamaProvider
from tests.support.providers import ScriptedLLM
from tests.test_conversation_flow import running_agent


def chunk(text: str = "", call: str = "", **usage: int) -> types.GenerateContentResponse:
    part = types.Part(function_call=types.FunctionCall(name=call, args={"a": 1})) if call else types.Part(text=text)
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(**usage),
    )


class FakeGemini:
    """Plays one script per request; an exception in it breaks the answer off there."""

    def __init__(self, *scripts: list[Any]) -> None:
        self.scripts = list(scripts)
        self.models_asked: list[str] = []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content_stream=self._start))

    async def _start(self, *, model: str, **_request: Any) -> AsyncIterator[Any]:
        self.models_asked.append(model)
        script = self.scripts.pop(0)

        async def play() -> AsyncIterator[Any]:
            for item in script:
                if isinstance(item, Exception):
                    raise item
                yield item

        return play()


def ask(provider: Any) -> tuple[LLMResponse, list[str]]:
    seen: list[str] = []
    return asyncio.run(provider.chat("", [{"role": "user", "content": "selam"}], [], seen.append)), seen


def test_gemini_text_calls_and_tokens_are_collected_from_all_pieces() -> None:
    client = FakeGemini(
        [
            chunk("Mer", prompt_token_count=5),
            chunk("haba", prompt_token_count=5, candidates_token_count=2),
            chunk(call="w"),
        ]
    )
    response, seen = ask(GeminiFlashProvider("", "one", client=client))
    assert (response.text, seen) == ("Merhaba", ["Mer", "Merhaba"])
    assert [(call.name, call.args) for call in response.tool_calls] == [("w", {"a": 1})]


def test_gemini_starts_over_when_an_answer_breaks_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gemini_flash, "RETRY_DELAY_SECONDS", 0)
    quota = Exception("429 RESOURCE_EXHAUSTED")
    client = FakeGemini(
        [chunk("Yar"), OSError("gone")], [chunk("Ya"), quota], [chunk("Tamam", candidates_token_count=3)]
    )
    provider = GeminiFlashProvider("", "one", ["two"], client=client)
    response, seen = ask(provider)
    assert client.models_asked == ["one", "one", "two"] and provider.model == "two"
    assert (response.text, seen, response.output_tokens) == ("Tamam", ["Yar", "Ya", "Tamam"], 3)


def ollama(*lines: dict[str, Any], sent: list[Any] | None = None) -> OllamaProvider:
    def answer(request: httpx.Request) -> httpx.Response:
        if sent is not None:
            sent.append(json.loads(request.content))
        return httpx.Response(200, content="\n".join(json.dumps(line) for line in lines))

    return OllamaProvider("tiny", context=8192, client=httpx.AsyncClient(transport=httpx.MockTransport(answer)))


def test_ollama_streams_and_is_told_how_much_to_keep_in_mind() -> None:
    sent: list[Any] = []
    response, seen = ask(
        ollama(
            {"message": {"content": "Mer"}},
            {"message": {"content": "haba"}},
            {"done": True, "prompt_eval_count": 7, "eval_count": 2},
            sent=sent,
        )
    )
    assert (response.text, seen, response.total_tokens) == ("Merhaba", ["Mer", "Merhaba"], 9)
    assert sent[0]["stream"] is True and sent[0]["options"] == {"num_ctx": 8192}


def test_an_ollama_answer_that_breaks_off_is_an_error() -> None:
    with pytest.raises(ProviderError):
        ask(ollama({"message": {"content": "Mer"}}, {"error": "out of memory"}))


class WritingLLM(ScriptedLLM):
    """Writes a first part, then waits for as long as the test wants."""

    def __init__(self, *responses: LLMResponse, wait: float = 0) -> None:
        super().__init__(responses)
        self.wait = wait

    async def chat(
        self, system_prompt: str, messages: list[dict], tools: list[dict], on_text: OnText | None = None
    ) -> LLMResponse:
        assert on_text is not None
        on_text("Bir")
        await asyncio.sleep(self.wait)
        return await super().chat(system_prompt, messages, tools)


@pytest.fixture
def shown() -> Any:
    seen: list[tuple[str, str, bool]] = []
    stops = []
    for event in ("message.partial", "message.assistant"):

        def note(event: str = event, **data: Any) -> None:
            seen.append((event, data["content"], bool(data.get("interrupted"))))

        stops.append((event, bus.on(event, note)))
    yield seen
    for event, handler in stops:
        bus.off(event, handler)


def test_the_answer_is_shown_while_it_is_written(isolated_db: Path, shown: list[Any]) -> None:
    async def scenario() -> None:
        await running_agent(WritingLLM(LLMResponse(text="Bir iki"))).send_text("say")

    asyncio.run(scenario())
    assert shown == [("message.partial", "Bir", False), ("message.assistant", "Bir iki", False)]


def test_a_stopped_answer_keeps_what_was_already_readable(isolated_db: Path, shown: list[Any]) -> None:
    async def scenario() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        agent = running_agent(WritingLLM(LLMResponse(text="hiç"), wait=30))
        waiting = asyncio.create_task(agent.send_text("say"))
        await asyncio.sleep(0.05)
        await agent.handle_command("cancel")
        await asyncio.wait_for(waiting, 1)
        assert agent._session is not None and agent._session.session_id is not None
        return agent._session.history.messages, sessions.get_session_messages(agent._session.session_id)

    remembered, saved = asyncio.run(scenario())
    assert shown[-1] == ("message.assistant", "Bir", True)
    assert [message["content"] for message in remembered] == ["say", "Bir"]
    assert saved[-1]["content"] == "Bir" and saved[-1]["tool_calls"] == [{"kind": "interrupted"}]


def test_text_before_a_tool_is_shown_but_saved_only_once(isolated_db: Path, shown: list[Any]) -> None:
    call = ToolCall(id="1", name="no_such_tool", args={})

    async def scenario() -> list[dict[str, Any]]:
        agent = running_agent(WritingLLM(LLMResponse(text="Bakıyorum", tool_calls=[call]), LLMResponse(text="Bitti")))
        await agent.send_text("bak")
        assert agent._session is not None and agent._session.session_id is not None
        return sessions.get_session_messages(agent._session.session_id)

    saved = asyncio.run(scenario())
    assert ("message.partial", "Bakıyorum", False) in shown
    assert [message["content"] for message in saved if message["role"] == "assistant"] == ["Bakıyorum", "Bitti"]


# ── History ───────────────────────────────────────────────────────────────


def test_the_oldest_questions_are_forgotten_as_a_whole() -> None:
    history = History()
    for number in range(4):
        history.ask(f"soru {number} " + "x" * 400, context_limit=1000)
        history.add("assistant", f"cevap {number}")
    contents = [message["content"] for message in history.messages]
    assert contents[0].startswith("soru 1") and contents[-1] == "cevap 3"
    history.ask("y" * 5000, context_limit=1000)  # Too long on its own, but it is what the user asks now.
    assert [message["content"] for message in history.messages] == ["y" * 5000]


def test_a_long_conversation_does_not_grow_forever() -> None:
    history = History()
    for number in range(200):
        history.ask(f"soru {number}", context_limit=1_000_000)
        history.add("assistant", "tamam")
    assert len(history.messages) < 100


def test_a_document_leaves_room_for_the_next_question() -> None:
    history = History()
    history.ask("d" * document_room(16_384), context_limit=16_384)
    history.add("assistant", "okudum")
    history.ask("Kaç sayfa?", context_limit=16_384)
    assert len(history.messages) == 3
