"""User decisions about tool calls that are waiting or running."""

from __future__ import annotations

from api.protocol import Context, Identifier, Payload, Request, RequestError, Router
from core.messages import msg
from core.tool_permissions import tool_execution_manager, tool_permission_manager

router = Router()


class ApprovalResponse(Request):
    approved: bool


class ExecutionCancel(Payload):
    execution_id: Identifier


@router.on("tool.approval.respond", error_type="tool.approval.error")
async def respond_to_approval(context: Context, data: ApprovalResponse) -> None:
    if not tool_permission_manager.resolve(data.request_id, data.approved):
        raise RequestError(msg("approval.expired"))
    await context.reply("tool.approval.response.accepted", approved=data.approved)


@router.on("tool.execution.cancel", error_type="tool.execution.cancel.error", correlate=("execution_id",))
async def cancel_execution(context: Context, data: ExecutionCancel) -> None:
    if not tool_execution_manager.cancel(data.execution_id):
        raise RequestError(msg("tool.not_running"))
    await context.reply("tool.execution.cancel.accepted")
