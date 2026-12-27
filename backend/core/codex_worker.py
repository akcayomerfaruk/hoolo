"""Lifecycle adapter for bounded read-only and approved workspace Codex tasks."""

from __future__ import annotations

import asyncio
import inspect
import json
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from config.settings import Settings
from core.codex_policy import CodexReadOnlyScope, authorize_codex_readonly
from core.codex_workspace import redact_codex_output
from core.messages import text


class CodexUnavailableError(RuntimeError):
    """Raised when Codex cannot safely accept work."""


class CodexQuotaExceededError(CodexUnavailableError):
    """Raised when the authenticated ChatGPT Codex allowance is exhausted."""


_CODEX_QUOTA_MESSAGE = (
    "ChatGPT Codex kullanım sınırına ulaşıldı. Hoolo ücretli API fallback'i başlatmadı. "
    "Kotanız yenilendiğinde görevi yeniden başlatabilirsiniz."
)
_CODEX_QUOTA_MARKERS = (
    "usagelimitexceeded",
    "usage_limit_exceeded",
    "usage limit exceeded",
    "usage limit reached",
    "rate_limit_reached",
    "credits_depleted",
    "quota exceeded",
)


def _account_type(account: Any) -> str:
    candidate = getattr(account, "root", account)
    if isinstance(candidate, dict):
        return str(candidate.get("type", ""))
    return str(getattr(candidate, "type", ""))


def _error_text(value: Any, *, depth: int = 0) -> str:
    if depth > 4 or value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(_error_text(item, depth=depth + 1) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return " ".join(_error_text(item, depth=depth + 1) for item in value)
    root = getattr(value, "root", None)
    enum_value = getattr(value, "value", None)
    parts = [str(value)]
    for item in (root, enum_value, getattr(value, "message", None), getattr(value, "data", None)):
        if item is not None and item is not value:
            parts.append(_error_text(item, depth=depth + 1))
    return " ".join(parts)


def is_codex_quota_error(exc: BaseException) -> bool:
    """Recognize explicit quota signals without relabeling generic transport failures."""
    normalized = _error_text(exc).casefold().replace("-", "_")
    return any(marker in normalized for marker in _CODEX_QUOTA_MARKERS)


@dataclass(frozen=True)
class CodexAnalysisResult:
    response: str
    question: str | None
    validations: tuple[str, ...]
    risks: tuple[str, ...]
    duration_ms: int | None
    event_counts: dict[str, int]
    usage: dict[str, Any] | None


ProgressCallback = Callable[[str, dict[str, Any]], Awaitable[None] | None]
ActivityCallback = Callable[[], Awaitable[None] | None]
CancellationCheck = Callable[[], Awaitable[bool] | bool]


_TIMELINE_EVENTS = {
    "turn/started": "codex_turn_started",
    "item/started": "codex_item_started",
    "item/completed": "codex_item_completed",
    "thread/tokenUsage/updated": "codex_usage_updated",
    "turn/completed": "codex_turn_completed",
}

_ANALYSIS_OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "status": {"type": "string", "enum": ["completed", "needs_input"]},
        "response": {"type": "string"},
        "question": {"type": "string"},
        "validations": {"type": "array", "items": {"type": "string"}},
        "risks": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["status", "response", "question", "validations", "risks"],
}


class CodexWorker:
    """Own the SDK runtime and create deny-all, read-only analysis threads.

    The adapter deliberately has no API-key login path. A missing ChatGPT account
    is surfaced to the caller instead of silently falling back to paid API use.
    """

    def __init__(self, settings: Settings, *, sdk_factory: Callable[..., Any] | None = None) -> None:
        self._settings = settings
        self._sdk_factory = sdk_factory
        self._client: Any | None = None

    def _new_client(self) -> Any:
        try:
            from openai_codex import AsyncCodex, CodexConfig
        except ImportError as exc:
            raise CodexUnavailableError(
                "Codex SDK kurulu değil. Hoolo'yu codex opsiyonel bağımlılığıyla kurun."
            ) from exc
        factory = self._sdk_factory or AsyncCodex
        # The SDK-specific override avoids inheriting an unsupported global
        # service_tier value without changing the user's Codex configuration.
        return factory(
            CodexConfig(
                config_overrides=(
                    'service_tier="flex"',
                    "sandbox_workspace_write.network_access=false",
                    "sandbox_workspace_write.exclude_tmpdir_env_var=true",
                    "sandbox_workspace_write.exclude_slash_tmp=true",
                )
            )
        )

    async def start(self) -> Any:
        if self._client is None:
            self._client = self._new_client()
        return self._client

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.close()

    async def account_ready(self) -> bool:
        client = await self.start()
        response = await client.account(refresh_token=False)
        account = getattr(response, "account", None)
        if account is None:
            return False
        if self._settings.codex_allow_api_billing:
            return True
        return _account_type(account) == "chatgpt"

    async def prepare_readonly_thread(self, working_directory: str) -> tuple[Any, CodexReadOnlyScope]:
        scope = authorize_codex_readonly(self._settings, working_directory)
        if not await self.account_ready():
            raise CodexUnavailableError(
                text(
                    "Codex için ChatGPT oturumu bulunamadı. Bir defalık ChatGPT girişi gerekli.",
                    "Codex is not signed in to ChatGPT. Sign in once first.",
                )
            )

        from openai_codex import ApprovalMode, Sandbox

        thread = await (await self.start()).thread_start(
            approval_mode=ApprovalMode.deny_all,
            developer_instructions=(
                "Hoolo'nun salt-okunur analiz worker'ısın. Dosya oluşturma, değiştirme veya silme. "
                "Commit, push, dış mesaj ve destructive komut çalıştırma. Secret veya token değerlerini "
                "yanıta taşıma. Yalnızca verilen hedefi analiz et ve doğrulanmayan sonucu iddia etme."
            ),
            cwd=str(scope.working_directory),
            ephemeral=True,
            model=scope.model,
            sandbox=Sandbox.read_only,
            service_tier="flex",
        )
        return thread, scope

    async def prepare_workspace_thread(self, working_directory: str) -> tuple[Any, CodexReadOnlyScope]:
        scope = authorize_codex_readonly(self._settings, working_directory)
        if not await self.account_ready():
            raise CodexUnavailableError(
                text(
                    "Codex için ChatGPT oturumu bulunamadı. Bir defalık ChatGPT girişi gerekli.",
                    "Codex is not signed in to ChatGPT. Sign in once first.",
                )
            )

        from openai_codex import ApprovalMode, Sandbox

        thread = await (await self.start()).thread_start(
            approval_mode=ApprovalMode.deny_all,
            developer_instructions=(
                "Hoolo'nun kullanıcı tarafından tek görev için onaylanmış workspace worker'ısın. "
                "Yalnızca verilen hedef için gerekli dosyaları değiştir. Ağ erişimi, dış mesaj, "
                "secret okuma/yazma, destructive komut, git add, commit, push, branch, reset, clean "
                "ve checkout yasaktır. Kullanıcının önceden var olan değişikliklerini koru. "
                "Doğrulama yapabildiğin ölçüde testleri çalıştır ve sonucu dürüstçe raporla."
            ),
            cwd=str(scope.working_directory),
            ephemeral=True,
            model=scope.model,
            sandbox=Sandbox.workspace_write,
            service_tier="flex",
            config={
                "sandbox_workspace_write": {
                    "network_access": False,
                    "writable_roots": [],
                    "exclude_tmpdir_env_var": True,
                    "exclude_slash_tmp": True,
                }
            },
        )
        return thread, scope

    async def run_readonly_analysis(
        self,
        *,
        objective: str,
        working_directory: str,
        on_progress: ProgressCallback | None = None,
        on_activity: ActivityCallback | None = None,
        should_cancel: CancellationCheck | None = None,
    ) -> CodexAnalysisResult:
        """Run one verified read-only turn and expose stable milestone events."""
        return await self._run_structured_task(
            objective=objective,
            working_directory=working_directory,
            workspace_write=False,
            on_progress=on_progress,
            on_activity=on_activity,
            should_cancel=should_cancel,
        )

    async def run_workspace_task(
        self,
        *,
        objective: str,
        working_directory: str,
        on_progress: ProgressCallback | None = None,
        on_activity: ActivityCallback | None = None,
        should_cancel: CancellationCheck | None = None,
    ) -> CodexAnalysisResult:
        """Run one explicitly approved task inside the bounded workspace sandbox."""
        return await self._run_structured_task(
            objective=objective,
            working_directory=working_directory,
            workspace_write=True,
            on_progress=on_progress,
            on_activity=on_activity,
            should_cancel=should_cancel,
        )

    async def _run_structured_task(
        self,
        *,
        objective: str,
        working_directory: str,
        workspace_write: bool,
        on_progress: ProgressCallback | None,
        on_activity: ActivityCallback | None,
        should_cancel: CancellationCheck | None,
    ) -> CodexAnalysisResult:
        clean_objective = objective.strip()
        if not clean_objective:
            raise ValueError("Codex analiz hedefi boş olamaz.")
        if len(clean_objective) > 8_000:
            raise ValueError("Codex analiz hedefi çok uzun.")

        prepare = self.prepare_workspace_thread if workspace_write else self.prepare_readonly_thread
        thread, _ = await prepare(working_directory)
        structured_objective = (
            clean_objective + "\n\nYanıt sözleşmesi: Yararlı ve güvenli analizi tamamlayabiliyorsan status=completed, "
            "response alanında sonucu, question alanında boş metin, validations alanında gerçekten "
            "çalıştırdığın doğrulamaları ve risks alanında açık kalan riskleri döndür. Kullanıcı kararı olmadan "
            "güvenli biçimde ilerleyemiyorsan yalnızca tek, açık ve cevaplanabilir soru üret; "
            "status=needs_input, question alanında soruyu, response alanında kısa gerekçeyi ve diğer "
            "listelerde boş diziler döndür."
        )
        try:
            handle = await thread.turn(structured_objective, output_schema=_ANALYSIS_OUTPUT_SCHEMA)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if is_codex_quota_error(exc):
                raise CodexQuotaExceededError(_CODEX_QUOTA_MESSAGE) from None
            raise
        counts: Counter[str] = Counter()
        interrupted = False

        async def counted_stream() -> AsyncIterator[Any]:
            nonlocal interrupted
            async for event in handle.stream():
                method = str(event.method)
                counts[method] += 1
                if on_activity is not None:
                    activity_result = on_activity()
                    if inspect.isawaitable(activity_result):
                        await activity_result
                if should_cancel is not None and not interrupted:
                    cancel_result = should_cancel()
                    if inspect.isawaitable(cancel_result):
                        cancel_result = await cancel_result
                    if cancel_result:
                        interrupted = True
                        await handle.interrupt()
                normalized = _TIMELINE_EVENTS.get(method)
                if normalized and on_progress is not None:
                    callback_result = on_progress(normalized, {"method": method, "count": counts[method]})
                    if inspect.isawaitable(callback_result):
                        await callback_result
                yield event

        # The tested SDK version exposes the public notification stream but not
        # a public collector accepting an observer. Keeping the package pinned
        # lets Hoolo count that same stream once without starting a second turn.
        from openai_codex.api import _collect_async_turn_result

        try:
            result = await _collect_async_turn_result(counted_stream(), turn_id=handle.id)
        except asyncio.CancelledError:
            if not interrupted:
                await handle.interrupt()
            raise
        except Exception as exc:
            if is_codex_quota_error(exc):
                raise CodexQuotaExceededError(_CODEX_QUOTA_MESSAGE) from None
            raise
        raw_response = (result.final_response or "").strip()
        try:
            structured = json.loads(raw_response)
        except json.JSONDecodeError as exc:
            raise CodexUnavailableError("Codex yapılandırılmış analiz sonucu üretemedi.") from exc
        if not isinstance(structured, dict) or structured.get("status") not in {"completed", "needs_input"}:
            raise CodexUnavailableError("Codex analiz sonucu beklenen sözleşmeyle eşleşmedi.")
        response = redact_codex_output(str(structured.get("response", "")).strip())
        question = redact_codex_output(str(structured.get("question", "")).strip(), limit=2_000)
        validations = (
            tuple(redact_codex_output(str(item), limit=1_000) for item in structured.get("validations", [])[:20])
            if isinstance(structured.get("validations"), list)
            else ()
        )
        risks = (
            tuple(redact_codex_output(str(item), limit=1_000) for item in structured.get("risks", [])[:20])
            if isinstance(structured.get("risks"), list)
            else ()
        )
        if structured["status"] == "needs_input" and not question:
            raise CodexUnavailableError("Codex kullanıcı girdisi istedi ancak soru üretmedi.")
        if structured["status"] == "completed":
            question = ""
        usage = None
        if result.usage is not None:
            usage = result.usage.model_dump(mode="json")
        return CodexAnalysisResult(
            response=response,
            question=question or None,
            validations=validations,
            risks=risks,
            duration_ms=result.duration_ms,
            event_counts=dict(counts),
            usage=usage,
        )
