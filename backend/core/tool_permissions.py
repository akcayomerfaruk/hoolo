"""Thread-safe user approval coordination for consequential tool calls."""

from __future__ import annotations

import asyncio
import threading
import uuid
from dataclasses import dataclass

from core.bus import bus


@dataclass(frozen=True)
class ApprovalDecision:
    approved: bool
    reason: str


@dataclass
class _PendingApproval:
    loop: asyncio.AbstractEventLoop
    future: asyncio.Future[ApprovalDecision]


class ToolPermissionManager:
    def __init__(self) -> None:
        self._pending: dict[str, _PendingApproval] = {}
        self._lock = threading.Lock()

    async def request(
        self,
        *,
        tool_name: str,
        risk: str,
        summary: str,
        session_id: int,
        timeout_seconds: float = 45.0,
    ) -> tuple[str, ApprovalDecision]:
        request_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        future: asyncio.Future[ApprovalDecision] = loop.create_future()
        with self._lock:
            self._pending[request_id] = _PendingApproval(loop=loop, future=future)

        bus.emit(
            "tool.approval.requested",
            request_id=request_id,
            tool_name=tool_name,
            risk=risk,
            summary=summary,
            session_id=session_id,
            timeout_seconds=timeout_seconds,
        )
        try:
            decision = await asyncio.wait_for(future, timeout=timeout_seconds)
        except TimeoutError:
            decision = ApprovalDecision(False, "approval_timeout")
        finally:
            with self._lock:
                self._pending.pop(request_id, None)

        bus.emit(
            "tool.approval.resolved",
            request_id=request_id,
            tool_name=tool_name,
            approved=decision.approved,
            reason=decision.reason,
            session_id=session_id,
        )
        return request_id, decision

    def resolve(self, request_id: str, approved: bool) -> bool:
        with self._lock:
            pending = self._pending.get(request_id)
        if pending is None or pending.future.done():
            return False

        decision = ApprovalDecision(approved, "user_approved" if approved else "user_denied")

        def settle() -> None:
            if not pending.future.done():
                pending.future.set_result(decision)

        pending.loop.call_soon_threadsafe(settle)
        return True

    def pending_ids(self) -> set[str]:
        with self._lock:
            return set(self._pending)


tool_permission_manager = ToolPermissionManager()


@dataclass
class _RunningTool:
    loop: asyncio.AbstractEventLoop
    task: asyncio.Task[str]


class ToolExecutionManager:
    def __init__(self) -> None:
        self._running: dict[str, _RunningTool] = {}
        self._lock = threading.Lock()

    def register(self, execution_id: str, task: asyncio.Task[str]) -> None:
        with self._lock:
            self._running[execution_id] = _RunningTool(asyncio.get_running_loop(), task)

    def unregister(self, execution_id: str) -> None:
        with self._lock:
            self._running.pop(execution_id, None)

    def cancel(self, execution_id: str) -> bool:
        with self._lock:
            running = self._running.get(execution_id)
        if running is None or running.task.done():
            return False
        running.loop.call_soon_threadsafe(running.task.cancel)
        return True


tool_execution_manager = ToolExecutionManager()
