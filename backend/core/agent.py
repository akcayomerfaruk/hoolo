"""Brings the AI, the microphone, the voice, the schedule and the conversations together."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import actions as tool_registry
from automations.engine import AutomationEngine
from automations.steps import StepRunner
from config.settings import Settings
from core.bus import bus
from core.context_builder import ContextBuilder
from core.messages import msg
from core.scheduler import SchedulerService
from core.session import Session
from core.telemetry import runtime_telemetry
from core.voice import VoiceController
from core.windows_scheduler import remove_job, sync_job
from desktop.clipboard import clipboard_history
from documents.library import document_library
from memory import sessions
from memory.jobs import create_job, get_job
from memory.summarizer import summarize_session
from providers.base import LLMProvider, ProviderError, STTNoInput, STTProvider, SwitchableModel, TTSProvider
from providers.factory import create_llm, create_stt, create_tts

logger = logging.getLogger(__name__)

SUMMARY_TIMEOUT_SECONDS = 10


def _job_message(job: dict[str, Any]) -> str:
    payload = job.get("payload")
    message = payload.get("message") if isinstance(payload, dict) else None
    return message if isinstance(message, str) else str(job["title"])


class HooloAgent:
    """Lives on its own thread and event loop; `AgentBridge` carries requests to it."""

    def __init__(self, settings: Settings) -> None:
        self._settings: Settings = settings
        self._session: Session | None = None
        self._running: bool = False
        self._stop_started: bool = False
        self._message_lock = asyncio.Lock()
        self._answer_task: asyncio.Task[None] | None = None
        self._summaries: set[asyncio.Task[None]] = set()
        self._llm: LLMProvider | None = None
        self._stt: STTProvider | None = None
        self._tts: TTSProvider | None = None
        self._context_builder: ContextBuilder | None = None
        self._voice: VoiceController | None = None
        self._scheduler = SchedulerService()
        self._scheduler.register_handler("notification", self._handle_notification_job)
        self._scheduler.register_handler("reminder", self._handle_reminder_job)
        self._scheduler.register_handler("alarm", self._handle_alarm_job)
        self._alarm_waiters: dict[str, asyncio.Future[str]] = {}
        self.automations = AutomationEngine(StepRunner(settings, speak=self._announce, ask=self.answer_once))

    async def start(self) -> None:
        bus.set_loop(asyncio.get_event_loop())
        tool_registry.initialize_tools(self._settings)

        recovered_sessions = sessions.recover_open_sessions()
        if recovered_sessions:
            logger.warning(
                "Önceki beklenmeyen kapanıştan kalan %s session kapatıldı.",
                recovered_sessions,
            )

        self._llm = create_llm(self._settings)
        self._stt = create_stt(self._settings)
        self._tts = create_tts(self._settings)
        self._voice = VoiceController(
            self._tts,
            voice_reply_enabled=self._settings.voice_reply_enabled,
        )

        self._follow_clipboard()
        self._publish_providers()
        logger.info(
            "Sağlayıcılar hazır | AI: %s | Mikrofon: %s | Ses: %s",
            getattr(self._llm, "model", self._settings.llm_provider),
            self._settings.stt_provider,
            self._settings.tts_provider,
        )

        self._context_builder = self._new_context_builder()
        self._session = self._new_session(sessions.create_session(self._llm.name))
        self._announce_session()

        self._running = True
        await self._scheduler.start()
        await self.automations.start()
        await self._stt_loop()

    async def _handle_notification_job(self, job: dict[str, Any]) -> str:
        message = _job_message(job)
        bus.emit("job.notification", job=job, message=message)
        return message

    async def _handle_reminder_job(self, job: dict[str, Any]) -> str:
        with contextlib.suppress(OSError, ValueError):
            await asyncio.to_thread(remove_job, job["id"])
        message = _job_message(job)
        bus.emit("reminder.due", job=job, message=message)
        return message

    async def _handle_alarm_job(self, job: dict[str, Any]) -> str:
        with contextlib.suppress(OSError, ValueError):
            await asyncio.to_thread(remove_job, job["id"])
        if self._stt is not None:
            self._stt.request_stop()
        if self._voice is not None:
            await self._voice.stop_speaking()
        future: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        self._alarm_waiters[job["id"]] = future
        bus.emit("alarm.ringing", job=job)
        try:
            return await future
        finally:
            self._alarm_waiters.pop(job["id"], None)

    async def respond_to_alarm(
        self,
        job_id: str,
        action: str,
        *,
        snooze_minutes: int = 10,
    ) -> tuple[bool, dict[str, Any] | None]:
        waiter = self._alarm_waiters.get(job_id)
        if waiter is None or waiter.done() or action not in {"dismiss", "snooze"}:
            return False, None
        snoozed_job: dict[str, Any] | None = None
        if action == "snooze":
            minutes = max(1, min(int(snooze_minutes), 120))
            original_job = get_job(job_id)
            original_payload = original_job.get("payload", {}) if original_job else {}
            snoozed_job = await asyncio.to_thread(
                create_job,
                kind="alarm",
                title=original_job["title"] if original_job else "Ertelenen alarm",
                payload={**original_payload, "source_job_id": job_id},
                run_at=datetime.now(UTC) + timedelta(minutes=minutes),
                timezone_name=original_job["timezone"] if original_job else "UTC",
            )
            try:
                await asyncio.to_thread(sync_job, snoozed_job)
            except (OSError, ValueError):
                # Keep the in-app snooze alive, but surface that wake/start is
                # not guaranteed while Hoolo is closed.
                bus.emit(
                    "message.system",
                    content=msg("alarm.snooze_no_wake"),
                    level="error",
                )
        waiter.set_result("ertelendi" if action == "snooze" else "kapatıldı")
        if action == "dismiss":
            await self.automations.alarm_dismissed()
        bus.emit("alarm.stopped", job_id=job_id, action=action, snoozed_job=snoozed_job)
        return True, snoozed_job

    async def _stt_loop(self) -> None:
        """Wait for explicit one-shot microphone captures."""
        while self._running:
            try:
                if self._stt is None or self._voice is None:
                    await asyncio.sleep(1)
                    continue

                await self._voice.wait_until_listening()
                # Read the provider only now: settings may have replaced it meanwhile.
                text = await self._voice.listen_once(self._stt)
                if text and text.strip() and self._voice.can_accept_input:
                    # Classic microphone input is dictation. Return the
                    # transcript to the composer so the user can edit, cancel,
                    # or explicitly send it instead of committing it directly.
                    bus.emit("stt.transcript", content=text.strip())
                    self._voice.finish_turn()
            except asyncio.CancelledError:
                break
            except STTNoInput as exc:
                bus.emit("stt.no_input", reason=exc.reason)
            except ProviderError as exc:
                logger.warning("STT provider hatası [%s]: %s", exc.code, exc)
                bus.emit(
                    "message.system",
                    content=str(exc),
                    level="error",
                    code=exc.code,
                )
                await asyncio.sleep(2)
            except Exception:
                logger.exception("Dikte beklenmedik biçimde durdu.")
                bus.emit("message.system", content=msg("agent.error"), level="error")
                await asyncio.sleep(1)

    async def send_text(self, text: str, document_ids: list[str] | None = None) -> None:
        """Answer a typed message, with the documents the user added to it."""
        if self._session and text.strip():
            documents = document_library.take(document_ids or [])
            async with self._message_lock:
                session = self._session
                if session is None:
                    return
                self._answer_task = asyncio.create_task(session.process_message(text, documents=documents))
                try:
                    await self._answer_task
                except asyncio.CancelledError:
                    if not self._answer_task.cancelled():
                        raise  # The whole program is stopping, not just this answer.
                    logger.info("Yanıt kullanıcı tarafından durduruldu.")
                finally:
                    self._answer_task = None

    async def resume_conversation(self, session_id: int) -> bool:
        """Open an earlier conversation again, with its messages remembered."""
        async with self._message_lock:
            if self._session is None or session_id != self._session.session_id:
                messages = sessions.get_session_messages(session_id)
                if not messages:
                    return False
                session = self._new_session(session_id)
                session.history.restore(messages)
                await self._close_current_session()
                sessions.reopen_session(session_id)
                self._session = session
        self._announce_session()
        return True

    async def start_new_conversation(self) -> int:
        async with self._message_lock:
            session_id = sessions.create_session(self._llm.name if self._llm else "")
            try:
                session = self._new_session(session_id)
                await self._close_current_session()
            except Exception:
                sessions.end_session(session_id)  # Nothing was said in it, so it disappears.
                raise
            self._session = session
        self._announce_session()
        return session_id

    async def start_temporary_conversation(self) -> None:
        """Start an in-memory conversation that never writes messages or summaries."""
        async with self._message_lock:
            session = self._new_session(None)
            await self._close_current_session()
            self._session = session
        self._announce_session()

    def _new_session(self, session_id: int | None) -> Session:
        """Without a number nothing of it is saved."""
        if self._llm is None or self._tts is None or self._context_builder is None or self._voice is None:
            raise RuntimeError(msg("agent.not_ready"))
        return Session(self._llm, self._tts, self._context_builder, session_id, self._voice)

    def _new_context_builder(self) -> ContextBuilder:
        return ContextBuilder(getattr(self._llm, "context_limit", 100_000), self._settings.speaking_style)

    def _announce_session(self) -> None:
        if self._session is None or self._voice is None:
            return
        self._voice.publish_state()
        session_id = self._session.session_id
        bus.emit("conversation.session.changed", session_id=session_id, temporary=session_id is None)
        logger.info("Sohbet açıldı (#%s).", session_id or "geçici")

    async def _close_current_session(self) -> None:
        session_id = self._session.session_id if self._session else None
        self._session = None
        if session_id is None:
            return
        sessions.end_session(session_id)
        logger.info("Oturum #%s kapatıldı; mesaj geçmişi yerel olarak kaydedildi.", session_id)
        if self._llm:
            # The next conversation does not wait for the summary of the last one.
            task = asyncio.create_task(self._summarize(session_id, self._llm))
            self._summaries.add(task)
            task.add_done_callback(self._summaries.discard)

    @staticmethod
    async def _summarize(session_id: int, llm: LLMProvider) -> None:
        try:
            await asyncio.wait_for(summarize_session(session_id, llm), timeout=SUMMARY_TIMEOUT_SECONDS)
        except TimeoutError:
            logger.warning("Oturum özetleme zamanında tamamlanamadı.")
        except ProviderError as exc:
            logger.info("Oturum özetlenmedi: %s", exc)
        except Exception:
            logger.warning("Oturum özetlenemedi.", exc_info=True)

    async def handle_command(self, command: str, *, enabled: bool | None = None) -> None:
        if command == "finish_dictation":
            if self._stt is not None:
                self._stt.request_stop()
            return
        if self._voice is None:
            return
        if command == "cancel":
            if self._answer_task is not None:
                self._answer_task.cancel()
        elif command == "pause":
            if self._stt is not None:
                self._stt.request_stop()
            await self._voice.pause()
        elif command == "resume":
            self._voice.resume()
        elif command == "stop_tts":
            await self._voice.stop_speaking()
        elif command == "voice_reply" and isinstance(enabled, bool):
            try:
                updated = await asyncio.to_thread(
                    Settings.update_voice_reply_preference,
                    enabled=enabled,
                )
            except (OSError, ValueError) as exc:
                logger.warning("Sesli yanıt tercihi kaydedilemedi: %s", exc)
                bus.emit(
                    "message.system",
                    content=msg("agent.voice_reply_not_saved"),
                    level="error",
                    code="settings_save_error",
                )
                return
            self._settings.voice_reply_enabled = updated.voice_reply_enabled
            await self._voice.set_voice_reply_enabled(updated.voice_reply_enabled)

    async def run_automation(self, automation_id: str) -> None:
        try:
            await self.automations.run_now(automation_id)
        except LookupError:
            bus.emit("automation.rejected", automation_id=automation_id, message=msg("automation.not_found"))
        except ValueError as exc:
            bus.emit("automation.rejected", automation_id=automation_id, message=str(exc))

    async def _announce(self, words: str) -> None:
        if self._voice is not None:
            await self._voice.announce(words)

    async def answer_once(self, prompt: str, instructions: str = "") -> str:
        """Answer outside the open conversation and without tools; other instructions replace who Hoolo is."""
        if self._llm is None or self._context_builder is None:
            raise ValueError(msg("agent.not_ready"))
        instructions = instructions or self._context_builder.build_system_prompt()
        try:
            response = await self._llm.chat(instructions, [{"role": "user", "content": prompt}], [])
        except ProviderError as exc:
            raise ValueError(str(exc)) from exc
        if not response.text.strip():
            raise ValueError(msg("ai.unavailable"))
        return response.text.strip()

    async def select_gemini_model(self, model: str) -> None:
        """Switch the active Gemini model immediately without interrupting a turn."""
        if self._llm is None or self._settings.llm_provider != "gemini_flash":
            return
        if model not in self._settings.gemini_models:
            return
        async with self._message_lock:
            self._use_model(model, self._settings.gemini_models)
            self._publish_providers()
        bus.emit("gemini.model.active", model=model)
        bus.emit("message.system", content=msg("agent.model_changed", model=model), level="info")

    def _publish_providers(self) -> None:
        runtime_telemetry.configure(
            provider=self._settings.llm_provider,
            model=getattr(self._llm, "model", self._settings.llm_provider),
            stt_provider=self._settings.stt_provider,
            tts_provider=self._settings.tts_provider,
        )

    def _follow_clipboard(self) -> None:
        """The history exists only while the user keeps the option on."""
        if self._settings.clipboard_history_enabled:
            clipboard_history.start()
        elif clipboard_history.running:
            clipboard_history.stop()

    async def apply_settings(self, settings: Settings) -> None:
        """Switch providers at once; a running answer finishes with the old ones."""
        if self._voice is None or self._session is None:
            self._settings = settings
            return
        previous_llm = self._llm
        async with self._message_lock:
            if self._stt is not None:
                self._stt.request_stop()
            await self._voice.stop_speaking()
            self._settings = settings
            self._llm = create_llm(settings)
            self._stt = create_stt(settings)
            self._tts = create_tts(settings)
            self._context_builder = self._new_context_builder()
            self._voice.replace_tts(self._tts)
            self._session.replace_providers(self._llm, self._tts, self._context_builder)
            self.automations.runner.settings = settings
            tool_registry.initialize_tools(settings)
            self._publish_providers()
        await asyncio.to_thread(self._follow_clipboard)
        await self._close_provider(previous_llm)
        bus.emit("providers.applied", settings=settings)
        logger.info("Ayarlar uygulandı | AI: %s", getattr(self._llm, "model", settings.llm_provider))

    @staticmethod
    async def _close_provider(provider: LLMProvider | None) -> None:
        close = getattr(provider, "close", None)
        if not callable(close):
            return
        try:
            result = close()
            if asyncio.iscoroutine(result):
                await result
        except Exception:
            logger.warning("Yapay zekâ bağlantısı temiz kapanmadı.", exc_info=True)

    async def update_gemini_model_order(self, settings: Settings) -> None:
        """Apply a saved failover chain without replacing the session's active model."""
        if self._llm is None or settings.llm_provider != "gemini_flash":
            return
        models = settings.gemini_models
        if not models:
            return
        async with self._message_lock:
            active_model = getattr(self._llm, "model", models[0])
            if active_model not in models:
                active_model = models[0]
            self._settings.gemini_model = settings.gemini_model
            self._settings.gemini_model_fallbacks = settings.gemini_model_fallbacks
            self._use_model(active_model, models)
            self._publish_providers()
        bus.emit("gemini.model.active", model=active_model)
        bus.emit("message.system", content=msg("agent.models_saved"), level="info")

    def _use_model(self, model: str, models: list[str]) -> None:
        if isinstance(self._llm, SwitchableModel):
            self._llm.model = model
            self._llm.fallback_models = self._fallbacks_after_active(models, model)

    @staticmethod
    def _fallbacks_after_active(models: list[str], active_model: str) -> list[str]:
        """Continue from the active model, wrapping to the start of the saved chain."""
        if active_model not in models:
            return models[1:]
        active_index = models.index(active_model)
        return models[active_index + 1 :] + models[:active_index]

    async def stop(self) -> None:
        if self._stop_started:
            return
        self._stop_started = True
        self._running = False
        await self.automations.stop()
        await self._scheduler.stop()
        if self._voice:
            self._voice.shutdown()
        if self._stt:
            try:
                await self._stt.stop()
            except Exception:
                logger.warning("Mikrofon temiz kapanmadı.", exc_info=True)
        if self._tts:
            try:
                await self._tts.stop()
            except Exception:
                logger.warning("Ses çıkışı temiz kapanmadı.", exc_info=True)

        async with self._message_lock:
            await self._close_current_session()
        if self._summaries:
            await asyncio.wait(self._summaries)
        bus.emit("conversation.session.changed", session_id=None)

        await self._close_provider(self._llm)
