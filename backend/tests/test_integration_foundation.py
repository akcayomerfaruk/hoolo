from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from api.server import app
from config.settings import Settings
from core.session import Session
from core.voice import VoiceController
from memory.sessions import SessionManager
from memory.tool_audit import record_tool_audit
from providers.base import LLMResponse, ToolCall
from tests.support.providers import RecordingTTS, ScriptedLLM


class FakeContextBuilder:
    def build_system_prompt(self, **_kwargs) -> str:
        return "system"


def test_isolated_sqlite_fixture_applies_migrations_and_keeps_runtime_db_untouched(isolated_db: Path) -> None:
    session_id = SessionManager.create_session("mock_llm")
    SessionManager.add_message(session_id, "user", "fixture mesajı")
    record_tool_audit(
        execution_id="fixture-exec",
        approval_request_id=None,
        session_id=session_id,
        tool_call_id="fixture-call",
        tool_name="system_info",
        risk="read",
        outcome="completed",
        argument_keys=["query"],
    )

    assert isolated_db.exists()
    assert SessionManager.get_session_messages(session_id)[0]["content"] == "fixture mesajı"


def test_websocket_auth_and_security_contract_over_real_asgi_connection() -> None:
    settings = Settings(websocket_token="integration-secret")
    with patch("api.server.Settings.load", return_value=settings):
        with TestClient(app) as client:
            with client.websocket_connect(
                "/ws",
                headers={"origin": "http://127.0.0.1:5173"},
            ) as websocket:
                websocket.send_json({"type": "auth", "payload": {"token": "integration-secret"}})
                assert websocket.receive_json()["type"] == "auth.ok"
                websocket.send_json(
                    {
                        "type": "settings.security.get",
                        "payload": {"request_id": "security-integration"},
                    }
                )
                response = websocket.receive_json()

    assert response["type"] == "settings.security.result"
    assert response["payload"]["request_id"] == "security-integration"
    assert response["payload"]["screen_capture_policy"] == "ask"
    assert "write" in response["payload"]["approval_required_for"]


def test_websocket_rejects_wrong_token_over_real_asgi_connection() -> None:
    settings = Settings(websocket_token="integration-secret")
    with patch("api.server.Settings.load", return_value=settings):
        with TestClient(app) as client:
            with pytest.raises(WebSocketDisconnect) as closed:
                with client.websocket_connect(
                    "/ws",
                    headers={"origin": "http://127.0.0.1:5173"},
                ) as websocket:
                    websocket.send_json({"type": "auth", "payload": {"token": "wrong"}})
                    websocket.receive_json()
    assert closed.value.code == 1008


def test_tool_loop_stops_at_maximum_iterations() -> None:
    responses = [
        LLMResponse(
            text=f"tur-{index}",
            tool_calls=[ToolCall(id=f"call-{index}", name="system_info", args={"query": f"time-{index}"})],
        )
        for index in range(Session.MAX_TOOL_ITERATIONS)
    ]
    llm = ScriptedLLM(responses)
    tts = RecordingTTS()
    session = Session(
        llm=llm,
        tts=tts,
        context_builder=FakeContextBuilder(),  # type: ignore[arg-type]
        session_id=22,
        voice=VoiceController(tts),
    )
    session.voice.resume()

    async def run() -> None:
        with (
            patch("core.session.SessionManager.add_message", side_effect=range(1, 100)),
            patch("core.session.tool_registry.get_active_schemas", return_value=[]),
            patch("core.session.tool_registry.get_tool", return_value=None),
            patch("core.session.tool_registry.execute", new=AsyncMock(return_value="ok")) as execute,
            patch("core.session.record_tool_audit"),
        ):
            await session.process_message("sonsuz araç döngüsü")
        assert execute.await_count == Session.MAX_TOOL_ITERATIONS

    asyncio.run(run())

    assert len(llm.requests) == Session.MAX_TOOL_ITERATIONS
    assert tts.spoken == [f"tur-{Session.MAX_TOOL_ITERATIONS - 1}"]
