"""The one place where the parts of Hoolo tell each other what happened."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)


class EventBus:
    """Connects the agent loop, the API loop and worker threads.

    An async handler runs on the agent loop, a plain one on the thread that emits.
    """

    def __init__(self) -> None:
        self._handlers: dict[str, list[Callable[..., Any]]] = defaultdict(list)
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """The loop of the agent, which runs the async handlers."""
        self._loop = loop

    def on(self, event: str, handler: Callable[..., Any]) -> Callable[..., Any]:
        """Subscribe; also works as a decorator."""
        self._handlers[event].append(handler)
        return handler

    def off(self, event: str, handler: Callable[..., Any]) -> None:
        with contextlib.suppress(ValueError):
            self._handlers[event].remove(handler)

    def emit(self, event: str, **data: Any) -> None:
        """Tell every subscriber. Safe from any thread."""
        for handler in list(self._handlers.get(event, [])):
            if asyncio.iscoroutinefunction(handler):
                if self._loop and self._loop.is_running():
                    asyncio.run_coroutine_threadsafe(handler(**data), self._loop)
            else:
                try:
                    handler(**data)
                except Exception:
                    logger.exception("Olay işleyicisi başarısız oldu: %s", event)


bus = EventBus()
