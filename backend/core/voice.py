"""Central, testable voice state and STT/TTS coordination."""

from __future__ import annotations

import asyncio
from enum import StrEnum

from core.bus import bus
from providers.base import STTProvider, TTSProvider


class AgentState(StrEnum):
    LISTENING = "LISTENING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    PAUSED = "PAUSED"


class VoiceController:
    """Own agent voice state and ensure input/output audio never overlap."""

    def __init__(self, tts: TTSProvider, *, voice_reply_enabled: bool = True) -> None:
        self._tts = tts
        self._phase = AgentState.LISTENING
        # Never activate the microphone until the user explicitly chooses to listen.
        self._paused = True
        self._voice_reply_enabled = voice_reply_enabled
        self._shutting_down = False
        self._input_generation = 0
        self._microphone_lock = asyncio.Lock()
        self._listening_allowed = asyncio.Event()
        self._listening_allowed.clear()

    @property
    def state(self) -> AgentState:
        # PAUSED describes an idle, closed microphone. Thinking and speaking
        # remain visible even though classic input is closed for that turn.
        if self._paused and self._phase == AgentState.LISTENING:
            return AgentState.PAUSED
        return self._phase

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def voice_reply_enabled(self) -> bool:
        return self._voice_reply_enabled

    def replace_tts(self, tts: TTSProvider) -> None:
        self._tts = tts

    def publish_state(self) -> None:
        bus.emit(
            "agent.state_changed",
            state=self.state.value,
            voice_reply_enabled=self._voice_reply_enabled,
        )

    async def wait_until_listening(self) -> None:
        """Block until the user opens the microphone."""
        await self._listening_allowed.wait()

    async def listen_once(self, stt: STTProvider) -> str | None:
        """Wait for an explicit user action, then capture exactly one utterance."""
        await self._listening_allowed.wait()
        async with self._microphone_lock:
            if not self.can_accept_input:
                return None
            generation = self._input_generation
            captured = False
            bus.emit("stt.listening")
            try:
                text = await stt.listen_once()
                if generation != self._input_generation or not self.can_accept_input:
                    return None
                captured = bool(text and text.strip())
                # One microphone action owns one utterance. Do not let the STT
                # loop immediately capture another sentence while this turn is
                # being processed.
                self._listening_allowed.clear()
                return text
            finally:
                bus.emit("stt.stopped")
                if generation == self._input_generation and not captured:
                    self._paused = True
                    self._listening_allowed.clear()
                    self.publish_state()

    @property
    def can_accept_input(self) -> bool:
        return not self._shutting_down and not self._paused and self._phase == AgentState.LISTENING

    def begin_thinking(self) -> None:
        self._input_generation += 1
        self._phase = AgentState.THINKING
        self._listening_allowed.clear()
        self.publish_state()

    async def speak(self, text: str) -> None:
        """Speak when enabled, independently from the microphone input state."""
        if not self._voice_reply_enabled:
            return
        async with self._microphone_lock:
            if not self._voice_reply_enabled:
                return
            self._phase = AgentState.SPEAKING
            self.publish_state()
            bus.emit("tts.speaking")
            try:
                await self._tts.speak(text)
            finally:
                bus.emit("tts.done")

    async def announce(self, text: str) -> None:
        """Speak outside a conversation turn, then return to the state from before."""
        previous = self._phase
        try:
            await self.speak(text)
        finally:
            if self._phase == AgentState.SPEAKING:
                self._phase = previous if previous != AgentState.SPEAKING else AgentState.LISTENING
                self.publish_state()

    def finish_turn(self) -> None:
        self._phase = AgentState.LISTENING
        # Classic speech input is push-to-speak: every completed turn returns
        # to a closed microphone until the user explicitly starts it again.
        self._paused = True
        self._listening_allowed.clear()
        self.publish_state()

    async def pause(self) -> None:
        self._input_generation += 1
        self._paused = True
        self._listening_allowed.clear()
        await self._tts.stop()
        self.publish_state()

    def resume(self) -> None:
        self._paused = False
        if self._phase == AgentState.LISTENING:
            self._listening_allowed.set()
        self.publish_state()

    async def stop_speaking(self) -> None:
        if self._phase == AgentState.SPEAKING:
            await self._tts.stop()

    async def set_voice_reply_enabled(self, enabled: bool) -> None:
        self._voice_reply_enabled = enabled
        if not enabled and self._phase == AgentState.SPEAKING:
            await self._tts.stop()
        self.publish_state()

    def shutdown(self) -> None:
        """Release a listener waiting at the gate during application shutdown."""
        self._input_generation += 1
        self._shutting_down = True
        self._listening_allowed.set()
