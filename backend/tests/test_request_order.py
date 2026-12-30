"""Slow requests run beside the others; the rest keeps its order."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, patch

from api.connection import ConnectionManager
from api.protocol import Context, Request, RequestError, Router


def _message(message_type: str, request_id: str = "r") -> dict[str, Any]:
    return {"type": message_type, "payload": {"request_id": request_id}}


def test_a_slow_request_does_not_hold_up_the_next() -> None:
    router = Router(error_type="test.error")
    seen: list[str] = []

    async def scenario() -> None:
        finish = asyncio.Event()

        @router.on("slow", slow=True)
        async def slow(context: Context, data: Request) -> None:
            seen.append("slow started")
            await finish.wait()
            seen.append("slow done")
            raise RequestError("kötü haber")

        @router.on("quick")
        async def quick(context: Context, data: Request) -> None:
            await asyncio.sleep(0)
            seen.append("quick")

        with patch("api.connection.manager.send", new=AsyncMock()) as send:
            await router.dispatch(AsyncMock(), _message("slow", "1"))
            await router.dispatch(AsyncMock(), _message("quick", "2"))
            assert seen == ["slow started", "quick"]
            finish.set()
            await asyncio.sleep(0.01)
        assert seen[-1] == "slow done"
        assert send.await_args.args[1] == {
            "type": "test.error",
            "payload": {"request_id": "1", "message": "kötü haber"},
        }

    asyncio.run(scenario())


def test_an_answer_for_a_closed_window_is_dropped() -> None:
    manager = ConnectionManager()
    window = AsyncMock()
    window.send_text.side_effect = RuntimeError("closed")

    async def scenario() -> None:
        await manager.connect(window)
        await manager.send(window, {"type": "late"})

    asyncio.run(scenario())
    assert window not in manager.active_connections
