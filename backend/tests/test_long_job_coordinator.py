from __future__ import annotations

import asyncio
import contextlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from config.settings import Settings
from core.codex_worker import CodexAnalysisResult, CodexQuotaExceededError
from core.long_job_coordinator import LongJobCoordinator
from memory.long_jobs import answer_long_job_question, create_long_job, get_long_job


def initialize_git_repo(directory: str) -> None:
    root = Path(directory)
    subprocess.run(["git", "init", str(root)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "hoolo@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Hoolo Tests"], check=True)
    (root / "README.md").write_text("test\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-m", "initial"], check=True, capture_output=True)


class LongJobCoordinatorTests(unittest.IsolatedAsyncioTestCase):
    async def test_recovery_emits_only_when_jobs_were_recovered(self) -> None:
        coordinator = LongJobCoordinator(poll_interval=60)
        with (
            patch("core.long_job_coordinator.recover_stale_long_jobs", return_value=2),
            patch("core.long_job_coordinator.bus.emit") as emit,
        ):
            self.assertEqual(await coordinator.recover_once(), 2)
        emit.assert_called_once_with("long_tasks.recovered", count=2)

    async def test_start_and_stop_are_idempotent(self) -> None:
        coordinator = LongJobCoordinator(poll_interval=60)
        with patch.object(coordinator, "recover_once", new=AsyncMock(return_value=0)) as recover:
            await coordinator.start()
            first_runner = coordinator._runner
            await coordinator.start()
            self.assertIs(coordinator._runner, first_runner)
            recover.assert_awaited_once()
            await coordinator.stop()
            await coordinator.stop()
        self.assertIsNone(coordinator._runner)


def test_codex_job_is_completed_with_verified_timeline(isolated_db) -> None:
    class FakeCodexWorker:
        def __init__(self, settings):
            self.close = AsyncMock()

        async def account_ready(self):
            return True

        async def run_readonly_analysis(self, **kwargs):
            await kwargs["on_activity"]()
            await kwargs["on_progress"]("codex_turn_started", {"method": "turn/started", "count": 1})
            await kwargs["on_progress"]("codex_turn_completed", {"method": "turn/completed", "count": 1})
            return CodexAnalysisResult(
                response="Doğrulanmış analiz sonucu",
                question=None,
                validations=(),
                risks=(),
                duration_ms=250,
                event_counts={"turn/started": 1, "turn/completed": 1},
                usage=None,
            )

    with tempfile.TemporaryDirectory() as temp_dir:
        job = create_long_job(
            kind="codex_readonly_analysis",
            title="Codex analizi",
            objective="Projeyi analiz et",
            steps=[
                {"title": "İzni doğrula"},
                {"title": "Analizi çalıştır"},
                {"title": "Sonucu kaydet"},
            ],
            working_directory=temp_dir,
        )
        coordinator = LongJobCoordinator(
            Settings(codex_enabled=True, codex_allowed_roots=temp_dir),
            codex_worker_factory=FakeCodexWorker,
        )
        with patch("core.long_job_coordinator.bus.emit") as emit:
            assert asyncio.run(coordinator.process_once()) is True

    completed = get_long_job(job["id"], include_details=True)
    assert completed["status"] == "completed"
    assert completed["output_summary"] == "Doğrulanmış analiz sonucu"
    assert all(step["status"] == "completed" for step in completed["steps"])
    assert [event["kind"] for event in completed["events"] if event["kind"].startswith("codex_")] == [
        "codex_turn_started",
        "codex_turn_completed",
    ]
    assert any(call.args == ("long_task.updated",) for call in emit.call_args_list)


def test_codex_question_waits_and_exact_answer_resumes_same_job(isolated_db) -> None:
    class QuestionWorker:
        def __init__(self, settings):
            self.calls = 0
            self.close = AsyncMock()

        async def account_ready(self):
            return True

        async def run_readonly_analysis(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return CodexAnalysisResult(
                    response="Kapsam kararı gerekli.",
                    question="Backend mi frontend mi incelensin?",
                    validations=(),
                    risks=(),
                    duration_ms=10,
                    event_counts={"turn/completed": 1},
                    usage=None,
                )
            assert "Kullanıcı cevabı: Backend" in kwargs["objective"]
            return CodexAnalysisResult(
                response="Backend analizi tamamlandı.",
                question=None,
                validations=(),
                risks=(),
                duration_ms=20,
                event_counts={"turn/completed": 1},
                usage=None,
            )

    with tempfile.TemporaryDirectory() as temp_dir:
        job = create_long_job(
            kind="codex_readonly_analysis",
            title="Soru gerektiren analiz",
            objective="Seçili katmanı analiz et",
            steps=[{"title": "İzin"}, {"title": "Analiz"}, {"title": "Sonuç"}],
            working_directory=temp_dir,
        )
        coordinator = LongJobCoordinator(
            Settings(codex_enabled=True, codex_allowed_roots=temp_dir),
            codex_worker_factory=QuestionWorker,
        )

        assert asyncio.run(coordinator.process_once()) is True
        waiting = get_long_job(job["id"], include_details=True)
        assert waiting["status"] == "waiting_for_user"
        assert waiting["pending_question"] == "Backend mi frontend mi incelensin?"
        question_id = waiting["pending_question_id"]
        assert answer_long_job_question(job["id"], question_id, "Backend") is not None

        assert asyncio.run(coordinator.process_once()) is True
        completed = get_long_job(job["id"], include_details=True)

    assert completed["status"] == "completed"
    assert completed["output_summary"] == "Backend analizi tamamlandı."
    assert [event["kind"] for event in completed["events"] if event["kind"] in {"question", "answer"}] == [
        "question",
        "answer",
    ]


def test_codex_workspace_job_reports_only_task_changes_and_keeps_head(isolated_db) -> None:
    class WorkspaceWorker:
        def __init__(self, settings):
            self.close = AsyncMock()

        async def account_ready(self):
            return True

        async def run_readonly_analysis(self, **kwargs):
            assert "salt-okunur ön kontrol" in kwargs["objective"]
            return CodexAnalysisResult(
                response="README değişikliği planlandı.",
                question=None,
                validations=(),
                risks=(),
                duration_ms=10,
                event_counts={},
                usage=None,
            )

        async def run_workspace_task(self, **kwargs):
            Path(kwargs["working_directory"], "README.md").write_text("test\nyeni başlık\n", encoding="utf-8")
            return CodexAnalysisResult(
                response="README güncellendi.",
                question=None,
                validations=("pytest başarılı",),
                risks=("Görsel kontrol yapılmadı",),
                duration_ms=20,
                event_counts={},
                usage=None,
            )

    with tempfile.TemporaryDirectory() as temp_dir:
        initialize_git_repo(temp_dir)
        initial_head = subprocess.run(
            ["git", "-C", temp_dir, "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        job = create_long_job(
            kind="codex_workspace_write",
            title="README geliştir",
            objective="README dosyasına başlık ekle",
            steps=[
                {"title": "İzin"},
                {"title": "Ön kontrol"},
                {"title": "Uygulama"},
                {"title": "Özet"},
            ],
            working_directory=temp_dir,
        )
        coordinator = LongJobCoordinator(
            Settings(codex_enabled=True, codex_allowed_roots=temp_dir),
            codex_worker_factory=WorkspaceWorker,
        )
        assert asyncio.run(coordinator.process_once()) is True
        final_head = subprocess.run(
            ["git", "-C", temp_dir, "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    completed = get_long_job(job["id"], include_details=True)
    assert completed["status"] == "completed"
    assert all(step["status"] == "completed" for step in completed["steps"])
    assert initial_head == final_head
    assert "README.md" in completed["output_summary"]
    assert "pytest başarılı" in completed["output_summary"]
    assert "Görsel kontrol yapılmadı" in completed["output_summary"]
    event_kinds = [event["kind"] for event in completed["events"]]
    assert "codex_workspace_changed" in event_kinds
    assert "codex_validation_reported" in event_kinds
    assert "codex_risks_reported" in event_kinds


def test_workspace_job_interrupted_after_write_is_not_automatically_requeued(isolated_db) -> None:
    write_started = asyncio.Event()

    class InterruptedWorkspaceWorker:
        def __init__(self, settings):
            self.close = AsyncMock()

        async def account_ready(self):
            return True

        async def run_readonly_analysis(self, **kwargs):
            return CodexAnalysisResult(
                response="Plan hazır.",
                question=None,
                validations=(),
                risks=(),
                duration_ms=1,
                event_counts={},
                usage=None,
            )

        async def run_workspace_task(self, **kwargs):
            Path(kwargs["working_directory"], "README.md").write_text("kısmi değişiklik\n", encoding="utf-8")
            write_started.set()
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

    async def cancel_after_write(coordinator: LongJobCoordinator) -> None:
        task = asyncio.create_task(coordinator.process_once())
        await write_started.wait()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    with tempfile.TemporaryDirectory() as temp_dir:
        initialize_git_repo(temp_dir)
        job = create_long_job(
            kind="codex_workspace_write",
            title="Kesilen görev",
            objective="README değiştir",
            steps=[{"title": "İzin"}, {"title": "Plan"}, {"title": "Yaz"}, {"title": "Özet"}],
            working_directory=temp_dir,
        )
        coordinator = LongJobCoordinator(
            Settings(codex_enabled=True, codex_allowed_roots=temp_dir),
            codex_worker_factory=InterruptedWorkspaceWorker,
        )
        asyncio.run(cancel_after_write(coordinator))

    interrupted = get_long_job(job["id"], include_details=True)
    assert interrupted["status"] == "failed"
    assert "otomatik yeniden çalıştırılmadı" in interrupted["last_error"]
    assert any(event["kind"] == "codex_workspace_changed" for event in interrupted["events"])


def test_codex_quota_failure_is_clear_and_never_starts_billing_fallback(isolated_db) -> None:
    class QuotaWorker:
        def __init__(self, settings):
            assert settings.codex_allow_api_billing is False
            self.close = AsyncMock()

        async def account_ready(self):
            return True

        async def run_readonly_analysis(self, **kwargs):
            raise CodexQuotaExceededError(
                "ChatGPT Codex kullanım sınırına ulaşıldı. Hoolo ücretli API fallback'i başlatmadı. "
                "Kotanız yenilendiğinde görevi yeniden başlatabilirsiniz."
            )

    with tempfile.TemporaryDirectory() as temp_dir:
        job = create_long_job(
            kind="codex_readonly_analysis",
            title="Kota testi",
            objective="Projeyi incele",
            steps=[{"title": "İzin"}, {"title": "Analiz"}, {"title": "Sonuç"}],
            working_directory=temp_dir,
            resource_budget={"billing_fallback": False},
        )
        coordinator = LongJobCoordinator(
            Settings(
                codex_enabled=True,
                codex_allowed_roots=temp_dir,
                codex_allow_api_billing=False,
            ),
            codex_worker_factory=QuotaWorker,
        )
        assert asyncio.run(coordinator.process_once()) is True

    failed = get_long_job(job["id"], include_details=True)
    assert failed["status"] == "failed"
    assert "ücretli API fallback'i başlatmadı" in failed["last_error"]
    quota_event = next(event for event in failed["events"] if event["kind"] == "codex_quota_blocked")
    assert quota_event["data"] == {"billing_fallback": False, "automatic_retry": False}
