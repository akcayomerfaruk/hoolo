"""
core/bus.py — Thread-safe Event Bus.

Kullanım:
    from core.bus import bus
    bus.on('agent.state_changed', handler)
    bus.emit('agent.state_changed', state='THINKING')
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)


class EventBus:
    """
    Merkezi event bus. Main thread (Tkinter) ile asyncio thread arasında
    thread-safe mesajlaşma sağlar.

    Tanımlı event'ler:
        agent.state_changed  payload: state: str, voice_reply_enabled: bool
        agent.ready          payload: —
        conversation.new     payload: request_id: str
        conversation.new.succeeded payload: request_id: str, session_id: int
        conversation.new.failed payload: request_id: str, message: str
        conversation.session.changed payload: session_id: int | None
        message.user         payload: content: str, source/session_id/message_id
        message.assistant    payload: content: str, session_id: int, message_id: int
        message.system       payload: content: str, level: str
        tool.approval.requested payload: request_id/tool_name/risk/summary/session_id
        tool.approval.resolved payload: request_id/tool_name/approved/reason/session_id
        tool.executing       payload: execution_id/name/argument_keys/risk/session_id
        tool.completed       payload: execution_id/name/result/risk/outcome/session_id
        stt.listening        payload: —
        stt.stopped          payload: —
        stt.no_input         payload: reason: silence | unrecognized
        stt.transcript       payload: content: str
        tts.speaking         payload: —
        tts.done             payload: —
    """

    def __init__(self) -> None:
        self._handlers: dict[str, list[Callable[..., Any]]] = defaultdict(list)
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """AsyncIO event loop'unu kaydet. Agent başladığında çağrılır."""
        self._loop = loop

    def on(self, event: str, handler: Callable[..., Any]) -> Callable[..., Any]:
        """Handler'ı event'e abone et. Decorator olarak da kullanılabilir."""
        self._handlers[event].append(handler)
        return handler

    def off(self, event: str, handler: Callable[..., Any]) -> None:
        """Handler'ı event'ten çıkar."""
        with contextlib.suppress(ValueError):
            self._handlers[event].remove(handler)

    def emit(self, event: str, **data: Any) -> None:
        """
        Event yay. Thread-safe — her iki thread'den de çağrılabilir.

        Async handler'lar asyncio thread'inde, sync handler'lar
        çağıran thread'de çalışır.
        """
        for handler in list(self._handlers.get(event, [])):
            if asyncio.iscoroutinefunction(handler):
                if self._loop and self._loop.is_running():
                    asyncio.run_coroutine_threadsafe(handler(**data), self._loop)
            else:
                try:
                    handler(**data)
                except Exception:
                    logger.exception("Olay işleyicisi başarısız oldu: %s", event)

    def once(self, event: str, handler: Callable[..., Any]) -> None:
        """Handler'ı yalnızca bir kez çağır, sonra otomatik çıkar."""

        def _wrapper(**data: Any) -> None:
            self.off(event, _wrapper)
            handler(**data)

        self.on(event, _wrapper)

    def clear(self, event: str | None = None) -> None:
        """Belirli event'in veya tüm event'lerin handler'larını temizle."""
        if event:
            self._handlers.pop(event, None)
        else:
            self._handlers.clear()


# Uygulama genelinde tek instance
bus = EventBus()
