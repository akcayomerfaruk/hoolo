"""Chat with Google's Gemini models through the user's own key."""

from __future__ import annotations

import asyncio
from typing import Any

from google import genai
from google.genai import types

from core.messages import msg
from core.messages import text as localized
from providers.base import LLMProvider, LLMResponse, OnText, ProviderError, ToolCall
from providers.gemini_errors import classify_gemini_error

ATTEMPTS_PER_MODEL = 3
RETRY_DELAY_SECONDS = 2.0


class GeminiFlashProvider(LLMProvider):
    name = "gemini_flash"
    context_limit = 1_000_000

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-helium",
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
        on_text: OnText | None = None,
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
        return await self._generate(contents, config, on_text or (lambda written: None))

    async def _generate(
        self, contents: list[types.Content], config: types.GenerateContentConfig, on_text: OnText
    ) -> LLMResponse:
        """Try each model in the user's order; a used-up quota moves on to the next."""
        failure: ProviderError | None = None
        for model in dict.fromkeys([self.model, *self.fallback_models]):
            for attempt in range(1, ATTEMPTS_PER_MODEL + 1):
                try:
                    response = await self._stream(model, contents, config, on_text)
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

    async def _stream(
        self, model: str, contents: list[types.Content], config: types.GenerateContentConfig, on_text: OnText
    ) -> LLMResponse:
        answer = LLMResponse(text="")
        chunks = await self.client.aio.models.generate_content_stream(model=model, contents=contents, config=config)
        async for chunk in chunks:
            _add(answer, chunk, on_text)
        return answer


def _add(answer: LLMResponse, chunk: Any, on_text: OnText) -> None:
    candidates = getattr(chunk, "candidates", None) or []
    content = getattr(candidates[0], "content", None) if candidates else None
    for part in getattr(content, "parts", None) or []:
        if getattr(part, "text", None) and not getattr(part, "thought", None):
            answer.text += part.text
            on_text(answer.text)
        call = getattr(part, "function_call", None)
        if call:
            identifier = getattr(call, "id", None) or f"call_{len(answer.tool_calls)}_{call.name}"
            answer.tool_calls.append(ToolCall(id=str(identifier), name=str(call.name), args=dict(call.args or {})))

    usage = getattr(chunk, "usage_metadata", None)
    if usage is None:
        return
    # Every chunk counts from the beginning again.
    answer.input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
    answer.output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
    answer.total_tokens = int(getattr(usage, "total_token_count", 0) or answer.input_tokens + answer.output_tokens)
