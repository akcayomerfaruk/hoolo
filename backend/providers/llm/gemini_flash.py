"""Chat with Google's Gemini models through the user's own key."""

from __future__ import annotations

import asyncio
from typing import Any

from google import genai
from google.genai import types

from core.messages import msg
from core.messages import text as localized
from providers import register_provider
from providers.base import LLMProvider, LLMResponse, ProviderError, ToolCall
from providers.gemini_errors import classify_gemini_error

ATTEMPTS_PER_MODEL = 3
RETRY_DELAY_SECONDS = 2.0


@register_provider("llm", "gemini_flash")
class GeminiFlashProvider(LLMProvider):
    name = "gemini_flash"
    context_limit = 1_000_000

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.6-flash",
        fallback_models: list[str] | None = None,
        client: Any = None,
    ) -> None:
        if not api_key and client is None:
            raise ValueError(localized("Gemini API anahtarı boş olamaz.", "The Gemini key cannot be empty."))
        self.client = client or genai.Client(api_key=api_key)
        self.model = model
        self.fallback_models = [item for item in (fallback_models or []) if item and item != model]

    async def chat(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        contents = [
            types.Content(
                role="user" if item.get("role") == "user" else "model",
                parts=[types.Part(text=item.get("content") or "")],
            )
            for item in messages
        ]
        config = types.GenerateContentConfig(
            system_instruction=system_prompt or None,
            tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**schema) for schema in tools])]
            if tools
            else None,
        )
        return _to_response(await self._generate(contents, config))

    async def _generate(self, contents: list[types.Content], config: types.GenerateContentConfig) -> Any:
        """Try each model in the user's order; a used-up quota moves on to the next."""
        failure: ProviderError | None = None
        for model in dict.fromkeys([self.model, *self.fallback_models]):
            for attempt in range(1, ATTEMPTS_PER_MODEL + 1):
                try:
                    response = await self.client.aio.models.generate_content(
                        model=model, contents=contents, config=config
                    )
                except Exception as exc:
                    failure = classify_gemini_error(exc)
                    if failure.code in {"quota_exceeded", "model_not_found"}:
                        break
                    if not failure.retryable or attempt == ATTEMPTS_PER_MODEL:
                        raise failure from exc
                    await asyncio.sleep(RETRY_DELAY_SECONDS)
                else:
                    self.model = model
                    return response
        raise failure or ProviderError(msg("ai.unavailable"), code="service_unavailable", retryable=True)


def _to_response(response: Any) -> LLMResponse:
    candidates = getattr(response, "candidates", None) or []
    content = getattr(candidates[0], "content", None) if candidates else None
    text: list[str] = []
    calls: list[ToolCall] = []
    for index, part in enumerate(getattr(content, "parts", None) or []):
        if getattr(part, "text", None) and not getattr(part, "thought", None):
            text.append(part.text)
        call = getattr(part, "function_call", None)
        if call:
            identifier = getattr(call, "id", None) or f"call_{index}_{call.name}"
            calls.append(ToolCall(id=str(identifier), name=str(call.name), args=dict(call.args or {})))

    usage = getattr(response, "usage_metadata", None)
    input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
    output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
    return LLMResponse(
        text="".join(text),
        tool_calls=calls,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=int(getattr(usage, "total_token_count", 0) or input_tokens + output_tokens),
    )
