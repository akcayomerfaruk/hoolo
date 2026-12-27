"""One place that turns Gemini failures into messages the user can act on."""

from __future__ import annotations

from core.messages import msg
from providers.base import ProviderError


def classify_gemini_error(exc: Exception) -> ProviderError:
    if isinstance(exc, ProviderError):
        return exc
    detail = str(exc)
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status == 429 or "RESOURCE_EXHAUSTED" in detail or "quota" in detail.lower():
        return ProviderError(msg("ai.quota"), code="quota_exceeded")
    if (
        status in {401, 403}
        or "PERMISSION_DENIED" in detail
        or "API_KEY_INVALID" in detail
        or "API key not valid" in detail
    ):
        return ProviderError(msg("ai.unauthorized"), code="authentication_failed")
    if status == 404 or "NOT_FOUND" in detail:
        return ProviderError(msg("ai.model_missing"), code="model_not_found")
    return ProviderError(msg("ai.unavailable"), code="service_unavailable", retryable=True)
