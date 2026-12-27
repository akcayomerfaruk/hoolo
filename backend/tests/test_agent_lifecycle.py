import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from config.settings import Settings
from core.agent import HooloAgent


class ClosableLLM:
    def __init__(self) -> None:
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class AgentShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def test_alarm_waits_for_an_explicit_dismiss_response(self) -> None:
        agent = HooloAgent(Settings())
        job = {"id": "alarm-1", "title": "Uyan", "payload": {}}

        with (
            patch("core.agent.bus.emit") as emit,
            patch("core.agent.remove_job"),
        ):
            ringing = asyncio.create_task(agent._handle_alarm_job(job))
            for _ in range(10):
                if "alarm-1" in agent._alarm_waiters:
                    break
                await asyncio.sleep(0)
            accepted, snoozed = await agent.respond_to_alarm("alarm-1", "dismiss")
            result = await ringing

        self.assertTrue(accepted)
        self.assertIsNone(snoozed)
        self.assertEqual(result, "kapatıldı")
        self.assertTrue(any(call.args[0] == "alarm.ringing" for call in emit.call_args_list))
        self.assertTrue(any(call.args[0] == "alarm.stopped" for call in emit.call_args_list))

    async def test_stop_closes_session_before_summary_and_provider(self) -> None:
        agent = HooloAgent(Settings())
        agent._session_id = 42
        agent._llm = ClosableLLM()  # type: ignore[assignment]

        with (
            patch("core.agent.SessionManager.end_session") as end_session,
            patch("core.agent.summarize_session", new=AsyncMock(return_value="özet")) as summarize,
        ):
            await agent.stop()

        end_session.assert_called_once_with(42)
        summarize.assert_awaited_once_with(42, agent._llm)
        self.assertIsNone(agent._session_id)
        self.assertTrue(agent._llm.closed)

    async def test_stop_is_idempotent(self) -> None:
        agent = HooloAgent(Settings())

        with patch("core.agent.SessionManager.end_session") as end_session:
            await agent.stop()
            await agent.stop()

        end_session.assert_not_called()


class DictationLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_classic_stt_returns_a_draft_without_committing_the_message(self) -> None:
        agent = HooloAgent(Settings())
        session = SimpleNamespace(process_message=AsyncMock())
        agent._session = session  # type: ignore[assignment]
        agent._stt = SimpleNamespace()  # type: ignore[assignment]
        voice = SimpleNamespace(
            can_accept_input=True,
            wait_until_listening=AsyncMock(),
            listen_once=AsyncMock(return_value="düzenlenebilir dikte"),
            finish_turn=Mock(side_effect=lambda: setattr(agent, "_running", False)),
        )
        agent._voice = voice  # type: ignore[assignment]
        agent._running = True

        with patch("core.agent.bus.emit") as emit:
            await agent._stt_loop()

        emit.assert_called_once_with("stt.transcript", content="düzenlenebilir dikte")
        session.process_message.assert_not_awaited()
        voice.finish_turn.assert_called_once_with()

    async def test_finish_and_cancel_signal_the_active_stt_capture(self) -> None:
        agent = HooloAgent(Settings())
        stt = SimpleNamespace(request_stop=Mock())
        voice = SimpleNamespace(pause=AsyncMock())
        agent._stt = stt  # type: ignore[assignment]
        agent._voice = voice  # type: ignore[assignment]

        await agent.handle_command("finish_dictation")
        stt.request_stop.assert_called_once_with()
        voice.pause.assert_not_awaited()

        await agent.handle_command("pause")
        self.assertEqual(stt.request_stop.call_count, 2)
        voice.pause.assert_awaited_once_with()


class VoiceReplyPreferenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_saved_preference_is_applied_when_agent_starts(self) -> None:
        agent = HooloAgent(Settings(voice_reply_enabled=False))
        llm = SimpleNamespace(name="fake-llm", context_limit=4_096)
        stt = SimpleNamespace()
        tts = SimpleNamespace()
        agent._stt_loop = AsyncMock()  # type: ignore[method-assign]

        with (
            patch("core.agent.create_llm", return_value=llm),
            patch("core.agent.create_stt", return_value=stt),
            patch("core.agent.create_tts", return_value=tts),
            patch("core.agent.tool_registry.initialize_tools"),
            patch("core.agent.SessionManager.recover_open_sessions", return_value=0),
            patch("core.agent.SessionManager.create_session", return_value=42),
            patch("core.agent.VoiceController") as voice_controller,
            patch("core.agent.bus.emit"),
        ):
            await agent.start()

        voice_controller.assert_called_once_with(tts, voice_reply_enabled=False)

    async def test_command_persists_before_updating_runtime_state(self) -> None:
        agent = HooloAgent(Settings(voice_reply_enabled=True))
        voice = SimpleNamespace(set_voice_reply_enabled=AsyncMock())
        agent._voice = voice  # type: ignore[assignment]

        with patch(
            "core.agent.asyncio.to_thread",
            new=AsyncMock(return_value=Settings(voice_reply_enabled=False)),
        ) as persist:
            await agent.handle_command("voice_reply", enabled=False)

        persist.assert_awaited_once_with(
            Settings.update_voice_reply_preference,
            enabled=False,
        )
        voice.set_voice_reply_enabled.assert_awaited_once_with(False)
        self.assertFalse(agent._settings.voice_reply_enabled)

    async def test_failed_save_keeps_runtime_preference_unchanged(self) -> None:
        agent = HooloAgent(Settings(voice_reply_enabled=True))
        voice = SimpleNamespace(set_voice_reply_enabled=AsyncMock())
        agent._voice = voice  # type: ignore[assignment]

        with (
            patch("core.agent.asyncio.to_thread", new=AsyncMock(side_effect=OSError("readonly"))),
            patch("core.agent.bus.emit") as emit,
        ):
            await agent.handle_command("voice_reply", enabled=False)

        voice.set_voice_reply_enabled.assert_not_awaited()
        self.assertTrue(agent._settings.voice_reply_enabled)
        emit.assert_called_once_with(
            "message.system",
            content="Sesli yanıt tercihi kaydedilemedi.",
            level="error",
            code="settings_save_error",
        )


class NewConversationTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_conversation_closes_old_session_and_resets_in_memory_context(self) -> None:
        agent = HooloAgent(Settings())
        agent._llm = SimpleNamespace(name="fake-llm")  # type: ignore[assignment]
        agent._tts = SimpleNamespace()  # type: ignore[assignment]
        agent._context_builder = SimpleNamespace()  # type: ignore[assignment]
        agent._voice = SimpleNamespace(publish_state=Mock())  # type: ignore[assignment]
        agent._session_id = 41
        old_messages = [{"role": "user", "content": "eski gizli bağlam"}]
        agent._session = SimpleNamespace(_messages=old_messages)  # type: ignore[assignment]
        lifecycle: list[str] = []

        def end_session(session_id: int) -> None:
            self.assertEqual(session_id, 41)
            lifecycle.append("closed")

        async def summarize(session_id: int, llm: object) -> str:
            self.assertEqual(session_id, 41)
            self.assertIs(llm, agent._llm)
            lifecycle.append("summarized")
            return "özet"

        def create_session(provider_name: str) -> int:
            self.assertEqual(provider_name, "fake-llm")
            lifecycle.append("created")
            return 42

        with (
            patch("core.agent.SessionManager.end_session", side_effect=end_session),
            patch("core.agent.summarize_session", new=AsyncMock(side_effect=summarize)),
            patch("core.agent.SessionManager.create_session", side_effect=create_session),
        ):
            new_session_id = await agent.start_new_conversation()
            # The summary is written in the background, so the user does not wait for it.
            await asyncio.gather(*agent._summaries)

        self.assertEqual(lifecycle, ["created", "closed", "summarized"])
        self.assertEqual(new_session_id, 42)
        self.assertEqual(agent._session_id, 42)
        self.assertIsNotNone(agent._session)
        self.assertEqual(agent._session._messages, [])
        self.assertNotIn(old_messages[0], agent._session._messages)

    async def test_new_session_creation_failure_keeps_current_conversation_active(self) -> None:
        agent = HooloAgent(Settings())
        agent._llm = SimpleNamespace(name="fake-llm")  # type: ignore[assignment]
        agent._tts = SimpleNamespace()  # type: ignore[assignment]
        agent._context_builder = SimpleNamespace()  # type: ignore[assignment]
        agent._voice = SimpleNamespace(publish_state=Mock())  # type: ignore[assignment]
        old_session = SimpleNamespace(_messages=[{"role": "user", "content": "koru"}])
        agent._session_id = 41
        agent._session = old_session  # type: ignore[assignment]

        with (
            patch("core.agent.SessionManager.create_session", side_effect=RuntimeError("db error")),
            patch("core.agent.SessionManager.end_session") as end_session,
        ):
            with self.assertRaisesRegex(RuntimeError, "db error"):
                await agent.start_new_conversation()

        end_session.assert_not_called()
        self.assertEqual(agent._session_id, 41)
        self.assertIs(agent._session, old_session)


class GeminiModelSelectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.models = [
            "gemini-3.6-flash",
            "gemini-3.5-flash",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
        ]
        self.settings = Settings(
            gemini_model=self.models[0],
            gemini_model_fallbacks=",".join(self.models[1:]),
        )
        self.agent = HooloAgent(self.settings)
        self.agent._llm = SimpleNamespace(  # type: ignore[assignment]
            model=self.models[0],
            fallback_models=self.models[1:],
        )

    async def test_manual_selection_is_session_only_and_continues_from_selected_model(self) -> None:
        with patch("core.agent.bus.emit"):
            await self.agent.select_gemini_model(self.models[2])

        self.assertEqual(self.agent._llm.model, self.models[2])
        self.assertEqual(
            self.agent._llm.fallback_models,
            [self.models[3], self.models[0], self.models[1]],
        )
        self.assertEqual(self.agent._settings.gemini_model, self.models[0])

    async def test_saving_order_preserves_current_session_model(self) -> None:
        self.agent._llm.model = self.models[2]
        reordered = [
            self.models[1],
            self.models[3],
            self.models[2],
            self.models[0],
        ]
        updated_settings = Settings(
            gemini_model=reordered[0],
            gemini_model_fallbacks=",".join(reordered[1:]),
        )

        with patch("core.agent.bus.emit"):
            await self.agent.update_gemini_model_order(updated_settings)

        self.assertEqual(self.agent._llm.model, self.models[2])
        self.assertEqual(
            self.agent._llm.fallback_models,
            [self.models[0], self.models[1], self.models[3]],
        )
        self.assertEqual(self.agent._settings.gemini_models, reordered)


if __name__ == "__main__":
    unittest.main()
