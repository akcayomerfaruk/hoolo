"""The key check runs the real Google library against a small local server."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import ClassVar
from unittest.mock import AsyncMock, patch

import pytest

from api.handlers import setup
from core.messages import msg
from tests.support.requests import dispatch

KEY = "AIza-test-key"


class _Google(BaseHTTPRequestHandler):
    status = 200
    keys: ClassVar[list[str | None]] = []

    def do_GET(self) -> None:
        self.keys.append(self.headers.get("x-goog-api-key"))
        answer = {"models": [{"name": "models/test"}]} if self.status == 200 else {"error": {"code": self.status}}
        body = json.dumps(answer).encode()
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[_Google]]:
    monkeypatch.setattr(_Google, "status", 200)
    monkeypatch.setattr(_Google, "keys", [])
    server = HTTPServer(("127.0.0.1", 0), _Google)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    yield _Google
    server.shutdown()
    server.server_close()


def check(key: str = KEY) -> tuple[str, str]:
    message = {"type": "settings.credentials.test", "payload": {"request_id": "r1", "name": "gemini_api_key"}}
    message["payload"]["value"] = key  # type: ignore[index]
    with patch("api.connection.manager.send", new=AsyncMock()) as send:
        asyncio.run(dispatch(AsyncMock(), message))
    assert send.await_args is not None
    answer = send.await_args.args[1]
    return answer["type"], answer["payload"]["message"]


def test_a_working_key_reaches_google_and_is_accepted(google: type[_Google]) -> None:
    assert check() == ("settings.credentials.tested", msg("settings.key_valid"))
    assert google.keys == [KEY]


@pytest.mark.parametrize(
    ("status", "message"), [(400, "ai.unauthorized"), (403, "ai.unauthorized"), (503, "ai.unavailable")]
)
def test_the_answer_of_google_is_explained(google: type[_Google], status: int, message: str) -> None:
    google.status = status
    assert check() == ("settings.credentials.error", msg(message))


def test_text_that_cannot_be_a_key_is_not_sent(google: type[_Google]) -> None:
    assert check("anahtarım değil") == ("settings.credentials.error", msg("ai.unauthorized"))
    assert google.keys == []


def test_a_fault_in_hoolo_is_logged_without_the_key(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(key: str) -> None:
        raise RuntimeError(f"broken with {key}")

    monkeypatch.setattr(setup, "_list_one_model", broken)
    with caplog.at_level(logging.INFO):
        assert check() == ("settings.credentials.error", msg("settings.key_test_failed"))
    assert "RuntimeError" in caplog.text
    assert KEY not in caplog.text
