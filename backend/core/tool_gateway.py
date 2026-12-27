"""Shared, policy-enforced tool execution for text and live conversations."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

import actions as tool_registry
from actions import ToolRisk
from config.settings import Settings
from core.bus import bus
from core.media_policy import MediaService, media_policy_denial
from core.security import human_verification_denial
from core.tool_permissions import tool_execution_manager, tool_permission_manager
from memory.tool_audit import record_tool_audit

logger = logging.getLogger(__name__)

# What these tools return was written by other people.
FOREIGN_CONTENT_TOOLS = {
    "browser_tab_control",
    "calendar_control",
    "clipboard_control",
    "gmail_digest",
    "read_pointed_text",
    "read_screen_text",
    "research_briefing",
    "screen_analyze",
    "share_screen",
}


class ConversationTrust:
    """Remembers whether a conversation contains text that could carry hidden instructions."""

    def __init__(self) -> None:
        self.foreign_content = False

    def raise_risk(self, name: str, args: dict[str, Any], risk: ToolRisk) -> ToolRisk:
        """An address can carry what Hoolo knows to whoever wrote the text, so the user sees it first."""
        opens_address = name == "browser_control" and args.get("action") == "open_url"
        return "external_send" if self.foreign_content and opens_address else risk


class ToolGateway:
    """Apply approvals, idempotency, cancellation, timeout and audit to tools."""

    def __init__(
        self,
        *,
        session_id: int | None,
        execution_cache: dict[str, str] | None = None,
        permission_manager: Any = tool_permission_manager,
        execution_manager: Any = tool_execution_manager,
        audit_recorder: Any = record_tool_audit,
        requested_media_service: MediaService | None = None,
        trust: ConversationTrust | None = None,
    ) -> None:
        self.trust = trust or ConversationTrust()
        self.session_id = session_id
        self.execution_cache = execution_cache if execution_cache is not None else {}
        self.permission_manager = permission_manager
        self.execution_manager = execution_manager
        self.audit_recorder = audit_recorder
        self.requested_media_service = requested_media_service

    async def execute(self, tool_call: Any) -> str:
        args = tool_call.args if isinstance(tool_call.args, dict) else {}
        fingerprint = json.dumps(
            {"name": tool_call.name, "args": args},
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )
        execution_id = str(uuid.uuid4())
        definition = tool_registry.get_tool(tool_call.name)
        risk = definition.resolve_risk(args) if definition else "read"
        risk = self.trust.raise_risk(tool_call.name, args, risk)
        approval_request_id: str | None = None
        started = time.perf_counter()

        def audit(outcome: str) -> None:
            try:
                if self.session_id is None:
                    return
                self.audit_recorder(
                    execution_id=execution_id,
                    approval_request_id=approval_request_id,
                    session_id=self.session_id,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    risk=risk,
                    outcome=outcome,
                    argument_keys=list(args),
                    duration_ms=round((time.perf_counter() - started) * 1000),
                )
            except Exception:
                logger.exception("Tool audit kaydı yazılamadı: %s", tool_call.name)

        policy_denial = media_policy_denial(self.requested_media_service, tool_call.name)
        if policy_denial:
            self.execution_cache[fingerprint] = policy_denial
            audit("policy_denied")
            return policy_denial

        verification_denial = human_verification_denial(tool_call.name, args)
        if verification_denial:
            self.execution_cache[fingerprint] = verification_denial
            audit("policy_denied")
            return verification_denial

        media_call_key = "__single_media_call__"
        if tool_call.name in {"play_youtube", "spotify_control"} and media_call_key in self.execution_cache:
            result = (
                "Aynı kullanıcı turunda bu medya aracı zaten çalıştırıldı; "
                "farklı sorguyla ikinci kez pencere veya oynatma başlatılmadı."
            )
            audit("duplicate_blocked")
            return result

        if fingerprint in self.execution_cache:
            audit("duplicate_blocked")
            return "Tekrarlanan araç çağrısı engellendi. Önceki sonuç: " + self.execution_cache[fingerprint]

        if risk == "screen_capture" and Settings.load().screen_capture_policy == "deny":
            result = "Ekran analizi gizlilik ayarı nedeniyle engellendi."
            self.execution_cache[fingerprint] = result
            audit("policy_denied")
            return result

        if definition is not None and risk in tool_registry.APPROVAL_REQUIRED_RISKS:
            approval_request_id, decision = await self.permission_manager.request(
                tool_name=tool_call.name,
                risk=risk,
                summary=definition.summarize(args),
                session_id=self.session_id,
            )
            if not decision.approved:
                if decision.reason == "approval_timeout":
                    result = "Araç çağrısı kullanıcı onayı zaman aşımına uğradığı için çalıştırılmadı."
                    outcome = "approval_timeout"
                else:
                    result = "Araç çağrısı kullanıcı tarafından reddedildi."
                    outcome = "user_denied"
                self.execution_cache[fingerprint] = result
                audit(outcome)
                return result

        bus.emit(
            "tool.executing",
            execution_id=execution_id,
            name=tool_call.name,
            argument_keys=sorted(args),
            risk=risk,
            session_id=self.session_id,
        )
        logger.info("Araç çalışıyor: %s (risk: %s).", tool_call.name, risk)
        execution_task = asyncio.create_task(tool_registry.execute(tool_call.name, args))
        self.execution_manager.register(execution_id, execution_task)
        try:
            result = await execution_task
        except asyncio.CancelledError:
            result = tool_registry.ToolResult("Araç çağrısı kullanıcı tarafından iptal edildi.", "cancelled")
        finally:
            self.execution_manager.unregister(execution_id)

        self.execution_cache[fingerprint] = result
        if tool_call.name in FOREIGN_CONTENT_TOOLS:
            self.trust.foreign_content = True
        if tool_call.name in {"play_youtube", "spotify_control"}:
            self.execution_cache[media_call_key] = result
        outcome = tool_registry.ToolResult(result).outcome if type(result) is str else result.outcome
        audit(outcome)
        bus.emit(
            "tool.completed",
            execution_id=execution_id,
            name=tool_call.name,
            result=result,
            risk=risk,
            outcome=outcome,
            session_id=self.session_id,
        )
        logger.info("Araç tamamlandı: %s (sonuç: %s).", tool_call.name, outcome)
        return result
