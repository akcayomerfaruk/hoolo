from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import patch

from config.settings import Settings
from core.agent import HooloAgent
from core.context_builder import ContextBuilder
from core.session import Session
from core.voice import VoiceController
from memory import sessions
from providers.base import LLMResponse
from tests.support.providers import RecordingTTS, ScriptedLLM


def running_agent(llm: Any) -> HooloAgent:
    agent = HooloAgent(Settings())
    agent._llm, agent._tts = llm, RecordingTTS()
    agent._context_builder = ContextBuilder(4096)
    agent._voice = VoiceController(agent._tts)
    agent._session = Session(llm, agent._tts, agent._context_builder, sessions.create_session("test"), agent._voice)
    return agent


def test_an_old_conversation_continues_with_its_messages(isolated_db: Path) -> None:
    async def scenario() -> tuple[bool, bool, Any, int]:
        old = sessions.create_session("test")
        sessions.add_message(old, "user", "Adım Deniz")
        sessions.add_message(old, "assistant", "Memnun oldum")
        sessions.end_session(old)
        llm = ScriptedLLM([LLMResponse(text="Deniz")])
        agent = running_agent(llm)
        found, missing = await agent.resume_conversation(old), await agent.resume_conversation(9999)
        await agent.send_text("Adım ne?")
        return found, missing, llm.requests[-1]["messages"], old

    with patch("core.agent.summarize_session"):
        found, missing, sent, old = asyncio.run(scenario())
    assert found and not missing
    assert [message["content"] for message in sent[:3]] == ["Adım Deniz", "Memnun oldum", "Adım ne?"]
    assert len(sessions.get_session_messages(old)) == 4
    session = sessions.get_session(old)
    assert session is not None and session["ended_at"] is None


def test_an_answer_can_be_stopped_and_the_next_message_works(isolated_db: Path) -> None:
    class SlowOnce(ScriptedLLM):
        slow = True

        async def chat(self, *args: Any, **options: Any) -> LLMResponse:
            if self.slow:
                self.slow = False
                await asyncio.sleep(30)
            return await super().chat(*args, **options)

    async def scenario() -> list[dict[str, Any]]:
        agent = running_agent(SlowOnce([LLMResponse(text="tamam")]))
        waiting = asyncio.create_task(agent.send_text("uzun iş"))
        await asyncio.sleep(0.05)
        await agent.handle_command("cancel")
        await asyncio.wait_for(waiting, 1)
        await agent.send_text("devam")
        assert agent._session is not None and agent._session.session_id is not None
        return sessions.get_session_messages(agent._session.session_id)

    saved = asyncio.run(scenario())
    assert [message["content"] for message in saved] == ["uzun iş", "devam", "tamam"]


def test_a_new_conversation_does_not_wait_for_the_summary(isolated_db: Path) -> None:
    async def slow_summary(*_args: Any) -> None:
        await asyncio.sleep(5)

    async def scenario() -> None:
        agent = running_agent(ScriptedLLM([]))
        await asyncio.wait_for(agent.start_new_conversation(), 1)
        for task in agent._summaries:
            task.cancel()

    with patch("core.agent.summarize_session", slow_summary):
        asyncio.run(scenario())
