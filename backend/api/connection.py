"""Authenticated renderer connections and ordered message delivery."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self.active_connections: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._send_locks: dict[WebSocket, asyncio.Lock] = {}
        self._background: set[asyncio.Task[None]] = set()

    def set_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        self._loop = loop

    async def connect(self, websocket: WebSocket) -> None:
        self.active_connections.add(websocket)
        self._send_locks[websocket] = asyncio.Lock()
        logger.info("Güvenli arayüz bağlantısı kuruldu.")

    def disconnect(self, websocket: WebSocket) -> None:
        self.active_connections.discard(websocket)
        self._send_locks.pop(websocket, None)

    async def send(self, websocket: WebSocket, message: dict[str, Any]) -> None:
        """Serialize concurrent protocol sends for one renderer connection."""
        lock = self._send_locks.get(websocket) or asyncio.Lock()
        async with lock:
            await websocket.send_text(json.dumps(message, ensure_ascii=False))

    async def broadcast(self, message: dict[str, Any]) -> None:
        for connection in list(self.active_connections):
            try:
                await self.send(connection, message)
            except Exception:  # noqa: BLE001 - any transport failure means the client is gone
                self.disconnect(connection)

    def broadcast_threadsafe(self, message: dict[str, Any]) -> None:
        """Deliver an event raised on the agent thread to every renderer."""
        if self._loop is not None and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast(message), self._loop)

    def spawn(self, coroutine: Any) -> asyncio.Task[None]:
        """Run slow work beside the dispatcher and keep a reference until it ends."""
        task = asyncio.create_task(coroutine)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task


manager = ConnectionManager()
