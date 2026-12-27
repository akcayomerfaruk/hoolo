import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from config.settings import Settings
from core.codex_worker import (
    CodexQuotaExceededError,
    CodexUnavailableError,
    CodexWorker,
    is_codex_quota_error,
)


class CodexWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_chatgpt_login_does_not_start_a_thread(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            client = SimpleNamespace(
                account=AsyncMock(return_value=SimpleNamespace(account=None)),
                thread_start=AsyncMock(),
                close=AsyncMock(),
            )
            factory = Mock(return_value=client)
            settings = Settings(codex_enabled=True, codex_allowed_roots=temp_dir)
            worker = CodexWorker(settings, sdk_factory=factory)

            with self.assertRaisesRegex(CodexUnavailableError, "ChatGPT oturumu"):
                await worker.prepare_readonly_thread(temp_dir)

            client.thread_start.assert_not_awaited()
            await worker.close()
            client.close.assert_awaited_once()

    async def test_api_key_account_is_not_used_when_billing_fallback_is_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            client = SimpleNamespace(
                account=AsyncMock(return_value=SimpleNamespace(account={"type": "apiKey"})),
                thread_start=AsyncMock(),
                close=AsyncMock(),
            )
            worker = CodexWorker(
                Settings(
                    codex_enabled=True,
                    codex_allowed_roots=temp_dir,
                    codex_allow_api_billing=False,
                ),
                sdk_factory=Mock(return_value=client),
            )

            with self.assertRaisesRegex(CodexUnavailableError, "ChatGPT oturumu"):
                await worker.prepare_readonly_thread(temp_dir)

            client.thread_start.assert_not_awaited()

    async def test_thread_is_forced_to_deny_all_and_read_only(self) -> None:
        from openai_codex import ApprovalMode, Sandbox

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve()
            expected_thread = object()
            client = SimpleNamespace(
                account=AsyncMock(return_value=SimpleNamespace(account={"type": "chatgpt"})),
                thread_start=AsyncMock(return_value=expected_thread),
                close=AsyncMock(),
            )
            settings = Settings(
                codex_enabled=True,
                codex_allowed_roots=str(root),
                codex_model="gpt-5.6-terra",
            )
            worker = CodexWorker(settings, sdk_factory=Mock(return_value=client))

            thread, scope = await worker.prepare_readonly_thread(str(root))

            self.assertIs(thread, expected_thread)
            self.assertEqual(scope.working_directory, root)
            kwargs = client.thread_start.await_args.kwargs
            self.assertEqual(kwargs["approval_mode"], ApprovalMode.deny_all)
            self.assertEqual(kwargs["sandbox"], Sandbox.read_only)
            self.assertEqual(kwargs["cwd"], str(root))
            self.assertTrue(kwargs["ephemeral"])
            self.assertEqual(kwargs["service_tier"], "flex")
            self.assertIn("Commit, push", kwargs["developer_instructions"])

    async def test_workspace_thread_is_deny_all_without_network_or_extra_roots(self) -> None:
        from openai_codex import ApprovalMode, Sandbox

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve()
            client = SimpleNamespace(
                account=AsyncMock(return_value=SimpleNamespace(account={"type": "chatgpt"})),
                thread_start=AsyncMock(return_value=object()),
                close=AsyncMock(),
            )
            worker = CodexWorker(
                Settings(codex_enabled=True, codex_allowed_roots=str(root)),
                sdk_factory=Mock(return_value=client),
            )

            await worker.prepare_workspace_thread(str(root))

            kwargs = client.thread_start.await_args.kwargs
            self.assertEqual(kwargs["approval_mode"], ApprovalMode.deny_all)
            self.assertEqual(kwargs["sandbox"], Sandbox.workspace_write)
            self.assertFalse(kwargs["config"]["sandbox_workspace_write"]["network_access"])
            self.assertEqual(kwargs["config"]["sandbox_workspace_write"]["writable_roots"], [])
            self.assertIn("commit, push", kwargs["developer_instructions"])
            self.assertIn("destructive", kwargs["developer_instructions"])

    async def test_analysis_counts_one_stream_and_emits_only_milestones(self) -> None:
        events = [
            SimpleNamespace(method="turn/started"),
            SimpleNamespace(method="item/agentMessage/delta"),
            SimpleNamespace(method="item/agentMessage/delta"),
            SimpleNamespace(method="turn/completed"),
        ]

        class Handle:
            id = "turn-1"

            async def stream(self):
                for event in events:
                    yield event

        thread = SimpleNamespace(turn=AsyncMock(return_value=Handle()))
        result = SimpleNamespace(
            final_response='{"status":"completed","response":"güvenli sonuç","question":""}',
            duration_ms=125,
            usage=None,
        )

        async def collect(stream, *, turn_id):
            self.assertEqual(turn_id, "turn-1")
            async for _ in stream:
                pass
            return result

        worker = CodexWorker(Settings())
        progress = AsyncMock()
        with (
            patch.object(worker, "prepare_readonly_thread", new=AsyncMock(return_value=(thread, None))),
            patch("openai_codex.api._collect_async_turn_result", side_effect=collect),
        ):
            analysis = await worker.run_readonly_analysis(
                objective="Projeyi analiz et.",
                working_directory="C:\\project",
                on_progress=progress,
            )

        self.assertEqual(analysis.response, "güvenli sonuç")
        self.assertIsNone(analysis.question)
        self.assertEqual(analysis.event_counts["item/agentMessage/delta"], 2)
        self.assertEqual(
            [call.args[0] for call in progress.await_args_list],
            ["codex_turn_started", "codex_turn_completed"],
        )

    async def test_analysis_rejects_empty_or_oversized_objective(self) -> None:
        worker = CodexWorker(Settings())
        with self.assertRaises(ValueError):
            await worker.run_readonly_analysis(objective=" ", working_directory="C:\\project")
        with self.assertRaises(ValueError):
            await worker.run_readonly_analysis(objective="x" * 8_001, working_directory="C:\\project")

    async def test_analysis_forwards_cancellation_to_active_turn(self) -> None:
        class Handle:
            id = "turn-cancel"
            interrupt = AsyncMock()

            async def stream(self):
                yield SimpleNamespace(method="turn/started")
                yield SimpleNamespace(method="turn/completed")

        handle = Handle()
        thread = SimpleNamespace(turn=AsyncMock(return_value=handle))

        async def collect(stream, *, turn_id):
            async for _ in stream:
                pass
            return SimpleNamespace(
                final_response='{"status":"completed","response":"","question":""}',
                duration_ms=1,
                usage=None,
            )

        worker = CodexWorker(Settings())
        with (
            patch.object(worker, "prepare_readonly_thread", new=AsyncMock(return_value=(thread, None))),
            patch("openai_codex.api._collect_async_turn_result", side_effect=collect),
        ):
            await worker.run_readonly_analysis(
                objective="Analiz et",
                working_directory="C:\\project",
                should_cancel=AsyncMock(return_value=True),
            )
        handle.interrupt.assert_awaited_once()

    async def test_analysis_returns_one_structured_user_question(self) -> None:
        class Handle:
            id = "turn-question"

            async def stream(self):
                yield SimpleNamespace(method="turn/completed")

        thread = SimpleNamespace(turn=AsyncMock(return_value=Handle()))

        async def collect(stream, *, turn_id):
            async for _ in stream:
                pass
            return SimpleNamespace(
                final_response=(
                    '{"status":"needs_input","response":"Kapsam belirsiz.",'
                    '"question":"Backend mi frontend mi incelensin?"}'
                ),
                duration_ms=5,
                usage=None,
            )

        worker = CodexWorker(Settings())
        with (
            patch.object(worker, "prepare_readonly_thread", new=AsyncMock(return_value=(thread, None))),
            patch("openai_codex.api._collect_async_turn_result", side_effect=collect),
        ):
            analysis = await worker.run_readonly_analysis(
                objective="Projeyi incele",
                working_directory="C:\\project",
            )
        self.assertEqual(analysis.question, "Backend mi frontend mi incelensin?")

    async def test_explicit_sdk_usage_limit_fails_without_paid_fallback(self) -> None:
        thread = SimpleNamespace(turn=AsyncMock(side_effect=RuntimeError("turn failed: usageLimitExceeded")))
        worker = CodexWorker(Settings(codex_allow_api_billing=False))
        with patch.object(
            worker,
            "prepare_readonly_thread",
            new=AsyncMock(return_value=(thread, None)),
        ):
            with self.assertRaisesRegex(CodexQuotaExceededError, "ücretli API fallback'i başlatmadı"):
                await worker.run_readonly_analysis(
                    objective="Projeyi incele",
                    working_directory="C:\\project",
                )

    async def test_generic_sdk_failure_is_not_mislabeled_as_quota(self) -> None:
        thread = SimpleNamespace(turn=AsyncMock(side_effect=RuntimeError("connection closed")))
        worker = CodexWorker(Settings())
        with patch.object(
            worker,
            "prepare_readonly_thread",
            new=AsyncMock(return_value=(thread, None)),
        ):
            with self.assertRaisesRegex(RuntimeError, "connection closed"):
                await worker.run_readonly_analysis(
                    objective="Projeyi incele",
                    working_directory="C:\\project",
                )

    def test_only_explicit_limit_markers_are_classified_as_quota(self) -> None:
        self.assertTrue(is_codex_quota_error(RuntimeError("workspace_member_credits_depleted")))
        self.assertTrue(is_codex_quota_error(RuntimeError("quota exceeded")))
        self.assertFalse(is_codex_quota_error(RuntimeError("server overloaded")))
        self.assertFalse(is_codex_quota_error(RuntimeError("connection closed")))


if __name__ == "__main__":
    unittest.main()
