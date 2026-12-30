"""Sends a request the way a window does and waits until it is answered."""

from __future__ import annotations

import asyncio
from typing import Any

from api.connection import manager
from api.handlers import router


async def dispatch(websocket: Any, message: dict[str, Any]) -> None:
    await router.dispatch(websocket, message)
    await asyncio.gather(*manager._background)
