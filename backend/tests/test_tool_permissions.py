import asyncio
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import actions
from config.settings import Settings
from core.media_policy import detect_requested_media_service
from core.session import Session
from core.tool_gateway import ToolGateway
from core.tool_permissions import ApprovalDecision, ToolExecutionManager, ToolPermissionManager
from core.voice import VoiceController
from memory.db import MIGRATION_1, MIGRATION_3
from memory.tool_audit import record_tool_audit
from providers.base import LLMResponse, ToolCall


class FakeTTS:
    async def speak(self, _text: str) -> None:
        pass

    async def stop(self) -> None:
        pass


class FakeContextBuilder:
    def build_system_prompt(self, **_kwargs) -> str:
        return "system"


class RiskyLLM:
    def __init__(self, calls: list[ToolCall]) -> None:
        self.responses = [LLMResponse(text="", tool_calls=calls), LLMResponse(text="Bitti.")]

    async def chat(self, **_kwargs) -> LLMResponse:
        return self.responses.pop(0)


class ToolMetadataTests(unittest.TestCase):
    def test_all_active_tools_declare_valid_risk_and_removed_whatsapp_tool_is_absent(self) -> None:
        actions.initialize_tools(Settings(gemini_api_key="key"))
        tools = actions.get_all_tools()
        self.assertNotIn("send_whatsapp", tools)
        self.assertTrue(tools)
        for definition in tools.values():
            self.assertTrue(definition.declared_risks)
            self.assertTrue(set(definition.declared_risks) <= actions.VALID_TOOL_RISKS)

        calendar = tools["calendar_control"]
        self.assertEqual(calendar.resolve_risk({"action": "list"}), "read")
        self.assertEqual(calendar.resolve_risk({"action": "add"}), "write")
        self.assertEqual(calendar.resolve_risk({"action": "delete"}), "delete")
        spotify = tools["spotify_control"]
        self.assertEqual(spotify.resolve_risk({"action": "status"}), "read")
        self.assertEqual(spotify.resolve_risk({"action": "play"}), "open")


class ToolPermissionManagerTests(unittest.IsolatedAsyncioTestCase):
    async def test_correlated_user_decision_resolves_pending_request(self) -> None:
        manager = ToolPermissionManager()
        emitted: list[tuple[str, dict]] = []
        with patch("core.tool_permissions.bus.emit", side_effect=lambda event, **data: emitted.append((event, data))):
            task = asyncio.create_task(
                manager.request(
                    tool_name="delete_memory",
                    risk="delete",
                    summary="Bir kayıt silinecek",
                    session_id=3,
                    timeout_seconds=1,
                )
            )
            await asyncio.sleep(0)
            request_id = emitted[0][1]["request_id"]
            self.assertTrue(manager.resolve(request_id, True))
            resolved_id, decision = await task

        self.assertEqual(resolved_id, request_id)
        self.assertTrue(decision.approved)
        self.assertEqual(decision.reason, "user_approved")

    async def test_missing_response_fails_closed(self) -> None:
        manager = ToolPermissionManager()
        with patch("core.tool_permissions.bus.emit"):
            _, decision = await manager.request(
                tool_name="save_memory",
                risk="write",
                summary="Kaydet",
                session_id=3,
                timeout_seconds=0.01,
            )
        self.assertFalse(decision.approved)
        self.assertEqual(decision.reason, "approval_timeout")

    async def test_running_tool_can_be_cancelled_by_execution_id(self) -> None:
        manager = ToolExecutionManager()
        task = asyncio.create_task(asyncio.sleep(10, result="done"))
        manager.register("exec-1", task)
        self.assertTrue(manager.cancel("exec-1"))
        with self.assertRaises(asyncio.CancelledError):
            await task
        manager.unregister("exec-1")
        self.assertFalse(manager.cancel("exec-1"))


class SessionToolPermissionTests(unittest.IsolatedAsyncioTestCase):
    def make_session(self, calls: list[ToolCall]) -> Session:
        tts = FakeTTS()
        return Session(
            llm=RiskyLLM(calls),  # type: ignore[arg-type]
            tts=tts,  # type: ignore[arg-type]
            context_builder=FakeContextBuilder(),  # type: ignore[arg-type]
            session_id=9,
            voice=VoiceController(tts),  # type: ignore[arg-type]
        )

    async def test_denied_write_is_not_executed(self) -> None:
        definition = SimpleNamespace(
            resolve_risk=lambda _args: "write",
            summarize=lambda _args: "Hafızaya yazılacak",
        )
        execute = AsyncMock(return_value="yazıldı")
        with (
            patch("core.session.SessionManager.add_message", side_effect=range(1, 20)),
            patch("core.session.tool_registry.get_active_schemas", return_value=[]),
            patch("core.session.tool_registry.get_tool", return_value=definition),
            patch("core.session.tool_registry.execute", new=execute),
            patch(
                "core.session.tool_permission_manager.request",
                new=AsyncMock(return_value=("approval-1", ApprovalDecision(False, "user_denied"))),
            ),
            patch("core.session.record_tool_audit") as audit,
        ):
            await self.make_session([ToolCall(id="call-1", name="save_memory", args={"key": "x"})]).process_message(
                "Kaydet"
            )

        execute.assert_not_awaited()
        self.assertEqual(audit.call_args.kwargs["outcome"], "user_denied")

    async def test_duplicate_effectful_call_executes_once(self) -> None:
        definition = SimpleNamespace(
            resolve_risk=lambda _args: "write",
            summarize=lambda _args: "Hafızaya yazılacak",
        )
        execute = AsyncMock(return_value="yazıldı")
        call = ToolCall(id="call-1", name="save_memory", args={"key": "x"})
        with (
            patch("core.session.SessionManager.add_message", side_effect=range(1, 30)),
            patch("core.session.tool_registry.get_active_schemas", return_value=[]),
            patch("core.session.tool_registry.get_tool", return_value=definition),
            patch("core.session.tool_registry.execute", new=execute),
            patch(
                "core.session.tool_permission_manager.request",
                new=AsyncMock(return_value=("approval-1", ApprovalDecision(True, "user_approved"))),
            ) as request,
            patch("core.session.record_tool_audit") as audit,
        ):
            await self.make_session(
                [call, ToolCall(id="call-2", name="save_memory", args={"key": "x"})]
            ).process_message("Kaydet")

        execute.assert_awaited_once()
        request.assert_awaited_once()
        self.assertIn("duplicate_blocked", [item.kwargs["outcome"] for item in audit.call_args_list])


class MediaToolPolicyTests(unittest.IsolatedAsyncioTestCase):
    def test_detects_platform_names_with_turkish_suffixes(self) -> None:
        self.assertEqual(detect_requested_media_service("spotifydan Türk Marşı'nı aç"), "spotify")
        self.assertEqual(detect_requested_media_service("Spotify'da çal"), "spotify")
        self.assertEqual(detect_requested_media_service("YouTube'dan aç"), "youtube")

    async def test_spotify_request_cannot_fall_back_to_youtube(self) -> None:
        execute = AsyncMock(return_value="YouTube açıldı")
        gateway = ToolGateway(session_id=None, requested_media_service="spotify")
        with patch("core.tool_gateway.tool_registry.execute", new=execute):
            result = await gateway.execute(ToolCall(id="call-1", name="play_youtube", args={"query": "Türk Marşı"}))

        execute.assert_not_awaited()
        self.assertIn("Spotify", result)
        self.assertIn("YouTube açılamaz", result)

    async def test_media_tool_runs_only_once_per_user_turn_even_with_changed_query(self) -> None:
        execute = AsyncMock(return_value="YouTube açıldı")
        gateway = ToolGateway(session_id=None, requested_media_service="youtube")
        with patch("core.tool_gateway.tool_registry.execute", new=execute):
            first = await gateway.execute(ToolCall(id="call-1", name="play_youtube", args={"query": "Türk Marşı"}))
            second = await gateway.execute(
                ToolCall(id="call-2", name="play_youtube", args={"query": "Mozart Türk Marşı"})
            )

        self.assertEqual(first, "YouTube açıldı")
        self.assertIn("ikinci kez", second)
        execute.assert_awaited_once()


class HumanVerificationPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_captcha_target_is_blocked_before_tool_execution(self) -> None:
        execute = AsyncMock(return_value="sekme açıldı")
        gateway = ToolGateway(session_id=None)
        with (
            patch("core.tool_gateway.tool_registry.get_tool", return_value=None),
            patch("core.tool_gateway.tool_registry.execute", new=execute),
        ):
            result = await gateway.execute(
                ToolCall(
                    id="call-captcha",
                    name="browser_tab_control",
                    args={"action": "focus", "browser": "edge", "title": "reCAPTCHA"},
                )
            )

        execute.assert_not_awaited()
        self.assertIn("İnsan doğrulaması gerekli", result)


class ToolAuditTests(unittest.TestCase):
    def test_audit_stores_only_argument_keys(self) -> None:
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.executescript(MIGRATION_1)
        db.executescript(MIGRATION_3)
        with patch("memory.tool_audit.get_db", return_value=db):
            record_tool_audit(
                execution_id="exec-1",
                approval_request_id="approval-1",
                session_id=1,
                tool_call_id="call-1",
                tool_name="send_message",
                risk="external_send",
                outcome="user_denied",
                argument_keys=["recipient", "message"],
            )
        row = db.execute("SELECT * FROM tool_audit").fetchone()
        self.assertEqual(row["argument_keys"], '["message", "recipient"]')
        self.assertNotIn("secret body", repr(dict(row)))
        db.close()


if __name__ == "__main__":
    unittest.main()
