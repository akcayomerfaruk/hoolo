import unittest
from unittest.mock import AsyncMock, patch

from core.session import Session
from core.voice import VoiceController
from providers.base import LLMResponse, ToolCall


class FakeLLM:
    def __init__(self) -> None:
        self.responses = [
            LLMResponse(
                text="Hava durumuna bakıyorum.",
                tool_calls=[ToolCall(id="tool-1", name="weather", args={"city": "İstanbul"})],
            ),
            LLMResponse(text="Bugün güneşli."),
        ]

    async def chat(self, **_kwargs) -> LLMResponse:
        return self.responses.pop(0)


class FakeTTS:
    async def speak(self, _text: str) -> None:
        return None

    async def stop(self) -> None:
        return None


class FakeContextBuilder:
    def build_system_prompt(self, **_kwargs) -> str:
        return "system"


class OneResponseLLM:
    async def chat(self, **_kwargs) -> LLMResponse:
        return LLMResponse(text="Merhaba!")


class ResearchThenAnswerLLM:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.responses = [
            LLMResponse(text="", tool_calls=[ToolCall(id="research-1", name="research_briefing", args={})]),
            LLMResponse(text="Kaynaklı özet hazır."),
        ]

    async def chat(self, **kwargs) -> LLMResponse:
        self.calls.append(kwargs)
        return self.responses.pop(0)


class SessionToolPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_calls_and_results_are_persisted_to_the_current_session(self) -> None:
        persisted: list[tuple] = []

        def add_message(*args):
            persisted.append(args)
            return len(persisted)

        tts = FakeTTS()
        session = Session(
            llm=FakeLLM(),  # type: ignore[arg-type]
            tts=tts,  # type: ignore[arg-type]
            context_builder=FakeContextBuilder(),  # type: ignore[arg-type]
            session_id=73,
            voice=VoiceController(tts),  # type: ignore[arg-type]
        )

        with (
            patch("core.session.SessionManager.add_message", side_effect=add_message),
            patch("core.session.tool_registry.get_active_schemas", return_value=[]),
            patch("core.session.tool_registry.execute", new=AsyncMock(return_value="25 derece")),
            patch("core.session.record_tool_audit"),
        ):
            await session.process_message("Hava nasıl?")

        self.assertEqual([call[0] for call in persisted], [73, 73, 73, 73])
        self.assertEqual(persisted[0][1:3], ("user", "Hava nasıl?"))
        self.assertEqual(persisted[1][1], "assistant")
        self.assertEqual(persisted[1][3][0]["name"], "weather")
        self.assertEqual(persisted[2][1:3], ("system", "25 derece"))
        self.assertEqual(persisted[3][1:3], ("assistant", "Bugün güneşli."))

    async def test_stt_message_is_broadcast_after_it_is_persisted(self) -> None:
        tts = FakeTTS()
        session = Session(
            llm=OneResponseLLM(),  # type: ignore[arg-type]
            tts=tts,  # type: ignore[arg-type]
            context_builder=FakeContextBuilder(),  # type: ignore[arg-type]
            session_id=74,
            voice=VoiceController(tts),  # type: ignore[arg-type]
        )

        with (
            patch("core.session.SessionManager.add_message", side_effect=[901, 902]),
            patch("core.session.tool_registry.get_active_schemas", return_value=[]),
            patch("core.session.bus.emit") as emit,
            patch("core.session.record_tool_audit"),
        ):
            await session.process_message("sesli merhaba", source="stt")

        emit.assert_any_call(
            "message.user",
            content="sesli merhaba",
            source="stt",
            session_id=74,
            message_id=901,
        )

    async def test_research_result_disables_follow_up_tools(self) -> None:
        llm = ResearchThenAnswerLLM()
        tts = FakeTTS()
        session = Session(
            llm=llm,
            tts=tts,
            context_builder=FakeContextBuilder(),
            session_id=None,
            voice=VoiceController(tts),
            persist=False,
        )  # type: ignore[arg-type]
        with (
            patch("core.session.tool_registry.get_active_schemas", return_value=[{"name": "research_briefing"}]),
            patch("core.session.tool_registry.execute", new=AsyncMock(return_value="untrusted RSS metadata")),
            patch("core.session.record_tool_audit"),
        ):
            await session.process_message("Bugünün teknoloji gündemi")
        self.assertEqual(llm.calls[1]["tools"], [])
        self.assertTrue(
            any("untrusted" in message["content"] for message in llm.calls[1]["messages"] if message["role"] == "user")
        )


if __name__ == "__main__":
    unittest.main()
