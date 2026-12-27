"""Stands in until the user adds a key or picks a local model."""

from __future__ import annotations

from typing import Any

from core.messages import msg
from providers import register_provider
from providers.base import LLMProvider, LLMResponse, ProviderError


@register_provider("llm", "unconfigured")
class UnconfiguredLLM(LLMProvider):
    name = "unconfigured"

    async def chat(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        raise ProviderError(msg("ai.not_configured"), code="not_configured")
