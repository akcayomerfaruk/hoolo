"""Recovery and bounded execution for persistent long-running jobs."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from config.settings import Settings
from core.bus import bus
from core.codex_worker import CodexQuotaExceededError, CodexWorker
from core.codex_workspace import (
    WorkspaceInspectionError,
    WorkspaceSnapshot,
    capture_workspace_snapshot,
    changed_by_task,
    redact_codex_output,
)
from core.messages import text
from memory.long_jobs import (
    append_long_job_event,
    ask_long_job_question,
    claim_next_long_job,
    finish_long_job,
    get_long_job,
    heartbeat_long_job,
    long_job_cancel_requested,
    recover_stale_long_jobs,
    release_long_job,
    update_long_job_step,
)

logger = logging.getLogger(__name__)

CODEX_READONLY_JOB_KIND = "codex_readonly_analysis"
CODEX_WRITE_JOB_KIND = "codex_workspace_write"
CODEX_JOB_KINDS = (CODEX_READONLY_JOB_KIND, CODEX_WRITE_JOB_KIND)
_CODEX_EVENT_MESSAGES = {
    "codex_turn_started": "Codex analiz turu başladı.",
    "codex_item_started": "Codex yeni bir analiz öğesine başladı.",
    "codex_item_completed": "Codex bir analiz öğesini tamamladı.",
    "codex_usage_updated": "Codex kullanım verisi güncellendi.",
    "codex_turn_completed": "Codex analiz turu tamamlandı.",
}


class LongJobCoordinator:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        poll_interval: float = 30.0,
        stale_after: timedelta = timedelta(minutes=2),
        codex_worker_factory: Callable[[Settings], CodexWorker] = CodexWorker,
    ) -> None:
        self._settings = settings
        self._poll_interval = max(1.0, poll_interval)
        self._stale_after = stale_after
        self._worker_id = f"hoolo-codex-{uuid.uuid4()}"
        self._codex_worker_factory = codex_worker_factory
        self._codex_worker: CodexWorker | None = None
        self._stop_event = asyncio.Event()
        self._wake_event = asyncio.Event()
        self._runner: asyncio.Task[None] | None = None
        self._active_work: asyncio.Task[bool] | None = None
        self._subscribed = False

    async def start(self) -> None:
        if self._runner and not self._runner.done():
            return
        self._stop_event.clear()
        self._wake_event.clear()
        await self.recover_once()
        if not self._subscribed:
            bus.on("long_tasks.queued", self._on_job_queued)
            self._subscribed = True
        self._runner = asyncio.create_task(self._run(), name="hoolo-long-job-coordinator")
        self._wake_event.set()

    async def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._active_work and not self._active_work.done():
            self._active_work.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._active_work
        if self._runner:
            await self._runner
        self._active_work = None
        self._runner = None
        if self._codex_worker is not None:
            await self._codex_worker.close()
            self._codex_worker = None
        if self._subscribed:
            bus.off("long_tasks.queued", self._on_job_queued)
            self._subscribed = False

    def _on_job_queued(self, **_: Any) -> None:
        self._wake_event.set()

    async def recover_once(self) -> int:
        recovered = await asyncio.to_thread(recover_stale_long_jobs, stale_after=self._stale_after)
        if recovered:
            logger.warning("Sahipsiz kalan %s uzun görev güvenli duruma alındı.", recovered)
            bus.emit("long_tasks.recovered", count=recovered)
        return recovered

    async def process_once(self) -> bool:
        if self._settings is None or not self._settings.codex_enabled:
            return False
        job = await asyncio.to_thread(
            claim_next_long_job,
            self._worker_id,
            kinds=CODEX_JOB_KINDS,
        )
        if job is None:
            return False
        await self._execute_codex_job(job)
        return True

    async def _publish(self, job_id: str) -> None:
        job = await asyncio.to_thread(get_long_job, job_id, include_details=True)
        if job is not None:
            bus.emit("long_task.updated", job=job)

    async def _execute_codex_job(self, job: dict[str, Any]) -> None:
        if job["kind"] == CODEX_WRITE_JOB_KIND:
            await self._execute_codex_workspace_job(job)
            return
        await self._execute_codex_readonly_job(job)

    async def _execute_codex_readonly_job(self, job: dict[str, Any]) -> None:
        job_id = job["id"]
        steps = job.get("steps", [])
        current_step: dict[str, Any] | None = None
        last_heartbeat = datetime.now(UTC) - timedelta(minutes=1)

        async def set_step(position: int, status: str, summary: str = "") -> None:
            nonlocal current_step
            step = next((item for item in steps if item["position"] == position), None)
            if step is None or step["status"] in {"completed", "skipped"}:
                return
            current_step = step
            updated = await asyncio.to_thread(
                update_long_job_step,
                job_id,
                step["id"],
                self._worker_id,
                status=status,
                summary=summary,
            )
            if updated is not None:
                step["status"] = status
                await self._publish(job_id)

        async def activity() -> None:
            nonlocal last_heartbeat
            now = datetime.now(UTC)
            if now - last_heartbeat >= timedelta(seconds=15):
                await asyncio.to_thread(heartbeat_long_job, job_id, self._worker_id)
                last_heartbeat = now

        async def progress(kind: str, data: dict[str, Any]) -> None:
            await asyncio.to_thread(
                append_long_job_event,
                job_id,
                self._worker_id,
                kind,
                _CODEX_EVENT_MESSAGES[kind],
                data=data,
            )
            await self._publish(job_id)

        async def should_cancel() -> bool:
            return await asyncio.to_thread(long_job_cancel_requested, job_id, self._worker_id)

        try:
            await set_step(1, "running")
            if self._codex_worker is None:
                self._codex_worker = self._codex_worker_factory(self._settings or Settings.load())
            if not await self._codex_worker.account_ready():
                raise RuntimeError(text("Codex için ChatGPT oturumu bulunamadı.", "Codex is not signed in to ChatGPT."))
            await set_step(1, "completed", "ChatGPT oturumu ve izinli proje kökü doğrulandı.")

            await set_step(2, "running")
            question_events = [event for event in job.get("events", []) if event["kind"] == "question"]
            answer_events = [event for event in job.get("events", []) if event["kind"] == "answer"]
            if len(question_events) > 3:
                raise RuntimeError("Codex görevi izin verilen kullanıcı sorusu sınırını aştı.")
            prior_context = ""
            if answer_events:
                questions_by_id = {
                    event.get("data", {}).get("question_id"): event["message"] for event in question_events
                }
                exchanges: list[str] = []
                for event in answer_events[-3:]:
                    data = event.get("data", {})
                    question_id = data.get("question_id")
                    exchanges.append(
                        f"Soru: {questions_by_id.get(question_id, 'Önceki görev sorusu')}\n"
                        f"Kullanıcı cevabı: {str(data.get('answer', ''))[:4_000]}"
                    )
                prior_context = (
                    "\n\nAynı görevde daha önce kullanıcıdan alınan kesin cevaplar:\n"
                    + "\n\n".join(exchanges)
                    + "\nBu cevapları bağlayıcı görev bağlamı olarak kullan."
                )
            result = await self._codex_worker.run_readonly_analysis(
                objective=job["objective"] + prior_context,
                working_directory=job["working_directory"],
                on_progress=progress,
                on_activity=activity,
                should_cancel=should_cancel,
            )
            if await should_cancel():
                await set_step(2, "cancelled", "Kullanıcı isteğiyle Codex turu kesildi.")
                finished = await asyncio.to_thread(
                    finish_long_job, job_id, self._worker_id, outcome="cancelled", summary="Görev iptal edildi."
                )
            elif result.question:
                if len(question_events) >= 3:
                    raise RuntimeError("Codex aynı görevde üçten fazla kullanıcı sorusu soramaz.")
                waiting = await asyncio.to_thread(
                    ask_long_job_question,
                    job_id,
                    self._worker_id,
                    result.question,
                )
                if waiting is None:
                    raise RuntimeError("Codex sorusu uzun görevle ilişkilendirilemedi.")
                bus.emit("long_task.updated", job=waiting)
                return
            else:
                await set_step(2, "completed", f"Codex analizi {result.duration_ms or 0} ms içinde tamamlandı.")
                await set_step(3, "running")
                await set_step(3, "completed", "Salt-okunur analiz sonucu kaydedildi.")
                finished = await asyncio.to_thread(
                    finish_long_job,
                    job_id,
                    self._worker_id,
                    outcome="completed",
                    summary=result.response or "Codex analiz sonucu boş döndü.",
                )
            if finished is not None:
                bus.emit("long_task.updated", job=finished)
        except asyncio.CancelledError:
            await asyncio.to_thread(
                release_long_job,
                job_id,
                self._worker_id,
                "Hoolo kapanırken Codex görevi güvenli biçimde yeniden kuyruğa alındı.",
            )
            await self._publish(job_id)
            raise
        except Exception as exc:
            logger.exception("Codex uzun görevi başarısız oldu: %s", job_id)
            safe_error = redact_codex_output(str(exc), limit=2_000)
            if isinstance(exc, CodexQuotaExceededError):
                await self._record_quota_block(job_id)
            if current_step is not None:
                await set_step(current_step["position"], "failed", safe_error)
            finished = await asyncio.to_thread(
                finish_long_job,
                job_id,
                self._worker_id,
                outcome="failed",
                summary=safe_error,
            )
            if finished is not None:
                bus.emit("long_task.updated", job=finished)

    async def _execute_codex_workspace_job(self, job: dict[str, Any]) -> None:
        job_id = job["id"]
        steps = job.get("steps", [])
        current_step: dict[str, Any] | None = None
        before_snapshot: WorkspaceSnapshot | None = None
        last_heartbeat = datetime.now(UTC) - timedelta(minutes=1)

        async def set_step(position: int, status: str, summary: str = "") -> None:
            nonlocal current_step
            step = next((item for item in steps if item["position"] == position), None)
            if step is None or step["status"] in {"completed", "skipped"}:
                return
            current_step = step
            updated = await asyncio.to_thread(
                update_long_job_step,
                job_id,
                step["id"],
                self._worker_id,
                status=status,
                summary=summary,
            )
            if updated is not None:
                step["status"] = status
                await self._publish(job_id)

        async def activity() -> None:
            nonlocal last_heartbeat
            now = datetime.now(UTC)
            if now - last_heartbeat >= timedelta(seconds=15):
                await asyncio.to_thread(heartbeat_long_job, job_id, self._worker_id)
                last_heartbeat = now

        async def progress(kind: str, data: dict[str, Any]) -> None:
            await asyncio.to_thread(
                append_long_job_event,
                job_id,
                self._worker_id,
                kind,
                _CODEX_EVENT_MESSAGES[kind],
                data=data,
            )
            await self._publish(job_id)

        async def should_cancel() -> bool:
            return await asyncio.to_thread(long_job_cancel_requested, job_id, self._worker_id)

        try:
            await set_step(1, "running")
            if self._codex_worker is None:
                self._codex_worker = self._codex_worker_factory(self._settings or Settings.load())
            if not await self._codex_worker.account_ready():
                raise RuntimeError(text("Codex için ChatGPT oturumu bulunamadı.", "Codex is not signed in to ChatGPT."))
            await set_step(1, "completed", "ChatGPT oturumu ve izinli Git proje kökü doğrulandı.")

            question_events = [event for event in job.get("events", []) if event["kind"] == "question"]
            answer_events = [event for event in job.get("events", []) if event["kind"] == "answer"]
            if len(question_events) > 3:
                raise RuntimeError("Codex görevi izin verilen kullanıcı sorusu sınırını aştı.")
            prior_context = self._prior_answer_context(question_events, answer_events)

            await set_step(2, "running")
            preflight = await self._codex_worker.run_readonly_analysis(
                objective=(
                    "Bu yalnızca salt-okunur ön kontroldür; hiçbir dosyayı değiştirme. "
                    "Hedef için kesin kapsamı ve uygulanabilir kısa planı belirle. Kullanıcı kararı "
                    "gerekiyorsa needs_input döndür; gerekmiyorsa completed döndür.\n\n"
                    + job["objective"]
                    + prior_context
                ),
                working_directory=job["working_directory"],
                on_progress=progress,
                on_activity=activity,
                should_cancel=should_cancel,
            )
            if await should_cancel():
                await set_step(2, "cancelled", "Kullanıcı isteğiyle Codex ön kontrolü kesildi.")
                finished = await asyncio.to_thread(
                    finish_long_job,
                    job_id,
                    self._worker_id,
                    outcome="cancelled",
                    summary="Görev dosya değişikliği başlamadan iptal edildi.",
                )
                if finished is not None:
                    bus.emit("long_task.updated", job=finished)
                return
            if preflight.question:
                if len(question_events) >= 3:
                    raise RuntimeError("Codex aynı görevde üçten fazla kullanıcı sorusu soramaz.")
                waiting = await asyncio.to_thread(
                    ask_long_job_question,
                    job_id,
                    self._worker_id,
                    preflight.question,
                )
                if waiting is None:
                    raise RuntimeError("Codex sorusu uzun görevle ilişkilendirilemedi.")
                bus.emit("long_task.updated", job=waiting)
                return
            await set_step(2, "completed", f"Salt-okunur ön kontrol {preflight.duration_ms or 0} ms içinde tamamlandı.")

            before_snapshot = await asyncio.to_thread(capture_workspace_snapshot, job["working_directory"])
            await set_step(3, "running")
            implementation = await self._codex_worker.run_workspace_task(
                objective=(
                    job["objective"]
                    + prior_context
                    + "\n\nSalt-okunur ön kontrol sonucu:\n"
                    + (preflight.response or "Kapsam uygun bulundu.")
                    + "\n\nBu uygulama turunda yeni soru sorma. Karar eksikse dosyaları değiştirmeden "
                    "dur ve bunu risk olarak bildir."
                ),
                working_directory=job["working_directory"],
                on_progress=progress,
                on_activity=activity,
                should_cancel=should_cancel,
            )
            after_snapshot = await asyncio.to_thread(capture_workspace_snapshot, job["working_directory"])
            changed_files = changed_by_task(before_snapshot, after_snapshot)
            await self._record_workspace_changes(job_id, changed_files, failed=False)

            if before_snapshot.head != after_snapshot.head:
                raise RuntimeError(
                    "Codex yazma görevi Git HEAD değerini değiştirdi; commit/branch politikası ihlal edildi."
                )
            if await should_cancel():
                await set_step(
                    3,
                    "cancelled",
                    "Görev kesildi; kesilmeden önce oluşan dosya değişiklikleri korunuyor.",
                )
                finished = await asyncio.to_thread(
                    finish_long_job,
                    job_id,
                    self._worker_id,
                    outcome="cancelled",
                    summary="Görev iptal edildi; oluşmuş olabilecek değişiklikler geri alınmadı.",
                )
            elif implementation.question:
                raise RuntimeError(
                    text(
                        "Codex uygulama turunda yeni karar istedi; güvenlik gereği görev durduruldu.",
                        "Codex asked for a new decision while changing files, so the task was stopped to be safe.",
                    )
                )
            else:
                await set_step(3, "completed", f"{len(changed_files)} dosya değiştirildi.")
                await set_step(4, "running")
                validations = implementation.validations or ()
                risks = implementation.risks or ()
                await asyncio.to_thread(
                    append_long_job_event,
                    job_id,
                    self._worker_id,
                    "codex_validation_reported",
                    f"Codex {len(validations)} doğrulama sonucu bildirdi.",
                    data={"count": len(validations), "items": list(validations)[:50]},
                )
                await asyncio.to_thread(
                    append_long_job_event,
                    job_id,
                    self._worker_id,
                    "codex_risks_reported",
                    f"Codex {len(risks)} açık risk bildirdi.",
                    data={"count": len(risks), "items": list(risks)[:50]},
                )
                summary = self._workspace_summary(
                    implementation.response,
                    changed_files,
                    validations,
                    risks,
                )
                await set_step(4, "completed", "Değişiklik, doğrulama ve risk özeti kaydedildi.")
                finished = await asyncio.to_thread(
                    finish_long_job,
                    job_id,
                    self._worker_id,
                    outcome="completed",
                    summary=summary,
                )
            if finished is not None:
                bus.emit("long_task.updated", job=finished)
        except asyncio.CancelledError:
            if before_snapshot is None:
                await asyncio.to_thread(
                    release_long_job,
                    job_id,
                    self._worker_id,
                    "Hoolo yazma başlamadan kapanırken Codex görevi güvenli biçimde yeniden kuyruğa alındı.",
                )
                await self._publish(job_id)
            else:
                try:
                    after_snapshot = await asyncio.to_thread(capture_workspace_snapshot, job["working_directory"])
                    await self._record_workspace_changes(
                        job_id,
                        changed_by_task(before_snapshot, after_snapshot),
                        failed=True,
                    )
                except WorkspaceInspectionError:
                    logger.exception("Kesilen Codex görevinin workspace sonucu okunamadı: %s", job_id)
                finished = await asyncio.to_thread(
                    finish_long_job,
                    job_id,
                    self._worker_id,
                    outcome="failed",
                    summary=(
                        "Hoolo yazma sırasında kapandı. Olası dosya değişiklikleri korunuyor ve görev "
                        "çift uygulamayı önlemek için otomatik yeniden çalıştırılmadı."
                    ),
                )
                if finished is not None:
                    bus.emit("long_task.updated", job=finished)
            raise
        except Exception as exc:
            logger.exception("Codex workspace görevi başarısız oldu: %s", job_id)
            safe_error = redact_codex_output(str(exc), limit=2_000)
            if isinstance(exc, CodexQuotaExceededError):
                await self._record_quota_block(job_id)
            if before_snapshot is not None:
                try:
                    after_snapshot = await asyncio.to_thread(capture_workspace_snapshot, job["working_directory"])
                    await self._record_workspace_changes(
                        job_id,
                        changed_by_task(before_snapshot, after_snapshot),
                        failed=True,
                    )
                except WorkspaceInspectionError:
                    logger.exception("Başarısız Codex görevinin workspace sonucu okunamadı: %s", job_id)
            if current_step is not None:
                await set_step(current_step["position"], "failed", safe_error)
            finished = await asyncio.to_thread(
                finish_long_job,
                job_id,
                self._worker_id,
                outcome="failed",
                summary=safe_error,
            )
            if finished is not None:
                bus.emit("long_task.updated", job=finished)

    async def _record_workspace_changes(self, job_id: str, changed_files: list[str], *, failed: bool) -> None:
        prefix = "Başarısız Codex görevi" if failed else "Codex görevi"
        await asyncio.to_thread(
            append_long_job_event,
            job_id,
            self._worker_id,
            "codex_workspace_changed",
            f"{prefix} {len(changed_files)} dosyada değişiklik bıraktı.",
            data={"count": len(changed_files), "files": changed_files[:200]},
        )
        await self._publish(job_id)

    async def _record_quota_block(self, job_id: str) -> None:
        await asyncio.to_thread(
            append_long_job_event,
            job_id,
            self._worker_id,
            "codex_quota_blocked",
            "ChatGPT Codex kullanım sınırı nedeniyle görev durdu; ücretli API fallback başlatılmadı.",
            data={"billing_fallback": False, "automatic_retry": False},
        )
        await self._publish(job_id)

    @staticmethod
    def _prior_answer_context(question_events: list[dict[str, Any]], answer_events: list[dict[str, Any]]) -> str:
        if not answer_events:
            return ""
        questions_by_id = {event.get("data", {}).get("question_id"): event["message"] for event in question_events}
        exchanges: list[str] = []
        for event in answer_events[-3:]:
            data = event.get("data", {})
            question_id = data.get("question_id")
            exchanges.append(
                f"Soru: {questions_by_id.get(question_id, 'Önceki görev sorusu')}\n"
                f"Kullanıcı cevabı: {str(data.get('answer', ''))[:4_000]}"
            )
        return (
            "\n\nAynı görevde daha önce kullanıcıdan alınan kesin cevaplar:\n"
            + "\n\n".join(exchanges)
            + "\nBu cevapları bağlayıcı görev bağlamı olarak kullan."
        )

    @staticmethod
    def _workspace_summary(
        response: str,
        changed_files: list[str],
        validations: tuple[str, ...],
        risks: tuple[str, ...],
    ) -> str:
        files_text = "\n".join(f"- {item}" for item in changed_files) or "- Değişiklik yok."
        validations_text = "\n".join(f"- {item}" for item in validations) or "- Bildirilen doğrulama yok."
        risks_text = "\n".join(f"- {item}" for item in risks) or "- Bildirilen açık risk yok."
        return redact_codex_output(
            f"{response or 'Codex görevi tamamlandı.'}\n\n"
            f"Değişen dosyalar:\n{files_text}\n\n"
            f"Doğrulamalar:\n{validations_text}\n\n"
            f"Açık riskler:\n{risks_text}",
            limit=12_000,
        )

    async def _run(self) -> None:
        while not self._stop_event.is_set():
            self._wake_event.clear()
            try:
                self._active_work = asyncio.create_task(self.process_once(), name="hoolo-codex-long-job")
                processed = await self._active_work
                self._active_work = None
                if processed:
                    continue
                await asyncio.wait_for(self._wake_event.wait(), timeout=self._poll_interval)
            except TimeoutError:
                try:
                    await self.recover_once()
                except Exception:
                    logger.exception("Uzun görev recovery kontrolü başarısız oldu.")
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Uzun görev coordinator turu başarısız oldu.")
