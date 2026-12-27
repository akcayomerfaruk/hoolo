import asyncio
import unittest
from unittest.mock import patch

from core.voice import AgentState, VoiceController


class BlockingSTT:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def listen_once(self) -> str:
        self.started.set()
        await self.release.wait()
        return "merhaba"


class RecordingTTS:
    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.stopped = 0

    async def speak(self, text: str) -> None:
        self.spoken.append(text)

    async def stop(self) -> None:
        self.stopped += 1


class VoiceControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_microphone_starts_muted_until_user_resumes(self) -> None:
        voice = VoiceController(RecordingTTS())  # type: ignore[arg-type]

        self.assertEqual(voice.state, AgentState.PAUSED)
        self.assertFalse(voice.can_accept_input)

        voice.resume()

        self.assertEqual(voice.state, AgentState.LISTENING)
        self.assertTrue(voice.can_accept_input)

    async def test_tts_waits_for_active_microphone_capture_then_closes_input(self) -> None:
        tts = RecordingTTS()
        stt = BlockingSTT()
        voice = VoiceController(tts)  # type: ignore[arg-type]
        voice.resume()

        listen_task = asyncio.create_task(voice.listen_once(stt))  # type: ignore[arg-type]
        await stt.started.wait()
        voice.begin_thinking()
        speak_task = asyncio.create_task(voice.speak("yanıt"))
        await asyncio.sleep(0)

        self.assertEqual(tts.spoken, [])
        stt.release.set()
        await listen_task
        await speak_task
        self.assertEqual(tts.spoken, ["yanıt"])
        self.assertEqual(voice.state, AgentState.SPEAKING)

        voice.finish_turn()
        self.assertEqual(voice.state, AgentState.PAUSED)
        self.assertFalse(voice.can_accept_input)

    async def test_pause_resume_and_stop_speaking_are_predictable(self) -> None:
        tts = RecordingTTS()
        voice = VoiceController(tts)  # type: ignore[arg-type]

        await voice.pause()
        self.assertEqual(voice.state, AgentState.PAUSED)
        self.assertFalse(voice.can_accept_input)

        voice.resume()
        self.assertEqual(voice.state, AgentState.LISTENING)
        await voice.set_voice_reply_enabled(False)
        voice.begin_thinking()
        await voice.speak("sessiz yanıt")
        self.assertEqual(tts.spoken, [])

    async def test_voice_reply_is_independent_from_closed_microphone(self) -> None:
        tts = RecordingTTS()
        voice = VoiceController(tts)  # type: ignore[arg-type]

        await voice.pause()
        await voice.speak("mikrofon kapalıyken okunan yanıt")

        self.assertEqual(tts.spoken, ["mikrofon kapalıyken okunan yanıt"])
        self.assertEqual(voice.state, AgentState.SPEAKING)

    async def test_state_events_include_voice_reply_setting(self) -> None:
        tts = RecordingTTS()
        voice = VoiceController(tts)  # type: ignore[arg-type]

        with patch("core.voice.bus.emit") as emit:
            await voice.set_voice_reply_enabled(False)

        emit.assert_called_once_with(
            "agent.state_changed",
            state="PAUSED",
            voice_reply_enabled=False,
        )


if __name__ == "__main__":
    unittest.main()
