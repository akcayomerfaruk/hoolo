"""Carries interface requests from the event bus onto the agent's own loop."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from config.settings import Settings
from core.agent import HooloAgent
from core.bus import EventBus
from core.messages import msg

logger = logging.getLogger(__name__)


class AgentBridge:
    def __init__(self, agent: HooloAgent, loop: asyncio.AbstractEventLoop, bus: EventBus) -> None:
        self._agent = agent
        self._loop = loop
        self._bus = bus

    def connect(self) -> None:
        self._bus.on("message.user", self._on_user_message)
        self._bus.on("agent.command", self._on_command)
        self._bus.on("gemini.model.select", lambda model: self._run(self._agent.select_gemini_model(model)))
        self._bus.on(
            "gemini.models.update",
            lambda updated_settings: self._run(self._agent.update_gemini_model_order(updated_settings)),
        )
        self._bus.on("settings.changed", self._on_settings_changed)
        self._bus.on("conversation.new", self._on_new_conversation)
        self._bus.on("conversation.resume", self._on_resume_conversation)
        self._bus.on("conversation.temporary", self._on_temporary_conversation)
        self._bus.on("alarm.response", self._on_alarm_response)
        self._bus.on("automation.run", self._on_automation_run)
        self._bus.on(
            "automation.cancel", lambda automation_id: self._call(self._agent.automations.cancel, automation_id)
        )
        self._bus.on(
            "automations.changed", lambda automation_id: self._call(self._agent.automations.forget, automation_id)
        )

    def _run(self, coroutine: Coroutine[Any, Any, Any]) -> bool:
        if not self._loop.is_running():
            coroutine.close()
            return False
        future = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        future.add_done_callback(_log_failure)
        return True

    def _call(self, function: Callable[[str], object], argument: str) -> None:
        if self._loop.is_running():
            self._loop.call_soon_threadsafe(function, argument)

    def _on_user_message(
        self, content: str, source: str = "ui", document_ids: list[str] | None = None, **_: object
    ) -> None:
        if source != "stt":
            self._run(self._agent.send_text(content, document_ids))

    def _on_command(self, command: str, enabled: bool | None = None) -> None:
        self._run(self._agent.handle_command(command, enabled=enabled))

    def _on_settings_changed(self, settings: Settings) -> None:
        self._run(self._agent.apply_settings(settings))

    def _on_new_conversation(self, request_id: str) -> None:
        async def start() -> None:
            try:
                session_id = await self._agent.start_new_conversation()
            except Exception:
                logger.exception("Yeni sohbet başlatılamadı.")
                self._bus.emit(
                    "conversation.new.failed", request_id=request_id, message=msg("conversation.start_failed")
                )
            else:
                self._bus.emit("conversation.new.succeeded", request_id=request_id, session_id=session_id)

        if not self._run(start()):
            self._bus.emit("conversation.new.failed", request_id=request_id, message=msg("agent.not_ready"))

    def _on_resume_conversation(self, request_id: str, session_id: int) -> None:
        def failed(message: str) -> None:
            self._bus.emit("conversation.resume.failed", request_id=request_id, message=message)

        async def resume() -> None:
            try:
                found = await self._agent.resume_conversation(session_id)
            except Exception:
                logger.exception("Sohbete devam edilemedi.")
                failed(msg("conversation.resume_failed"))
                return
            if found:
                self._bus.emit("conversation.resume.succeeded", request_id=request_id, session_id=session_id)
            else:
                failed(msg("conversation.not_found"))

        if not self._run(resume()):
            failed(msg("agent.not_ready"))

    def _on_temporary_conversation(self, request_id: str) -> None:
        async def start() -> None:
            try:
                await self._agent.start_temporary_conversation()
            except Exception:
                logger.exception("Geçici sohbet başlatılamadı.")
                self._bus.emit(
                    "conversation.temporary.failed",
                    request_id=request_id,
                    message=msg("conversation.start_failed"),
                )
            else:
                self._bus.emit("conversation.temporary.succeeded", request_id=request_id)

        if not self._run(start()):
            self._bus.emit("conversation.temporary.failed", request_id=request_id, message=msg("agent.not_ready"))

    def _on_alarm_response(self, request_id: str, job_id: str, action: str, snooze_minutes: int = 10) -> None:
        async def respond() -> None:
            try:
                accepted, snoozed_job = await self._agent.respond_to_alarm(
                    job_id, action, snooze_minutes=snooze_minutes
                )
            except Exception:
                logger.exception("Alarm yanıtı işlenemedi.")
                accepted, snoozed_job = False, None
            if accepted:
                self._bus.emit(
                    "alarm.response.succeeded",
                    request_id=request_id,
                    job_id=job_id,
                    action=action,
                    snoozed_job=snoozed_job,
                )
            else:
                self._bus.emit("alarm.response.failed", request_id=request_id, job_id=job_id)

        self._run(respond())

    def _on_automation_run(self, automation_id: str) -> None:
        self._run(self._agent.run_automation(automation_id))


def _log_failure(future: Any) -> None:
    if not future.cancelled() and (error := future.exception()) is not None:
        logger.error("Asistan isteği tamamlanamadı.", exc_info=error)
