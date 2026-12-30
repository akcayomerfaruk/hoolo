"""Chat with a model that runs on this computer through Ollama."""

from __future__ import annotations

import copy
import json
import ssl
from typing import Any

import httpx

from core.messages import msg
from providers.base import LLMProvider, LLMResponse, OnText, ProviderError, ToolCall


def local_client(base_url: str, timeout: httpx.Timeout) -> httpx.AsyncClient:
    """Loading the certificates takes most of a second, and plain http on this computer needs none."""
    verify: Any = True if base_url.startswith("https:") else ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return httpx.AsyncClient(timeout=timeout, trust_env=False, verify=verify)


def to_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Tool definitions use Gemini's upper-case types; everyone else wants JSON Schema."""

    def convert(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: item.lower() if key == "type" and isinstance(item, str) else convert(item)
                for key, item in value.items()
            }
        return [convert(item) for item in value] if isinstance(value, list) else value

    converted: dict[str, Any] = convert(copy.deepcopy(schema))
    return converted


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(
        self,
        model: str = "llama3.2",
        base_url: str = "http://localhost:11434",
        context: int = 16_384,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.context_limit = context
        self.model = model
        self._url = f"{base_url.rstrip('/')}/api/chat"
        # Local models may need minutes for the first answer while they load.
        self._client = client or local_client(base_url, httpx.Timeout(300, connect=5))

    async def chat(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        on_text: OnText | None = None,
    ) -> LLMResponse:
        conversation = [{"role": "system", "content": system_prompt}] if system_prompt else []
        conversation += [
            {
                "role": "assistant" if item.get("role") == "assistant" else "user",
                "content": str(item.get("content") or ""),
            }
            for item in messages
        ]
        payload: dict[str, Any] = {"model": self.model, "messages": conversation, "stream": True}
        # Left alone, Ollama keeps so little in mind that the tools alone would fill it.
        payload["options"] = {"num_ctx": self.context_limit}
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": schema["name"],
                        "description": schema.get("description", ""),
                        "parameters": to_json_schema(schema.get("parameters") or {"type": "OBJECT", "properties": {}}),
                    },
                }
                for schema in tools
            ]
        return await self._stream(payload, on_text or (lambda written: None))

    async def _stream(self, payload: dict[str, Any], on_text: OnText) -> LLMResponse:
        answer = LLMResponse(text="")
        try:
            async with self._client.stream("POST", self._url, json=payload) as response:
                if response.status_code == 404:
                    raise ProviderError(msg("provider.ollama.no_model", model=self.model), code="model_not_found")
                if response.status_code == 400 and "tools" in payload:
                    await response.aread()
                    if "does not support tools" in response.text:
                        without_tools = {key: value for key, value in payload.items() if key != "tools"}
                        return await self._stream(without_tools, on_text)
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if line.strip():
                        _add(answer, json.loads(line), on_text)
        except httpx.TimeoutException as exc:
            raise ProviderError(msg("ai.local_timeout"), code="service_unavailable", retryable=True) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(msg("provider.ollama.offline"), code="service_unavailable", retryable=True) from exc
        return answer

    async def close(self) -> None:
        await self._client.aclose()


def _add(answer: LLMResponse, chunk: Any, on_text: OnText) -> None:
    if not isinstance(chunk, dict) or chunk.get("error"):
        raise ValueError("Ollama stopped in the middle of the answer")
    message = chunk.get("message") or {}
    if message.get("content"):
        answer.text += str(message["content"])
        on_text(answer.text)
    for call in message.get("tool_calls") or []:
        answer.tool_calls.append(_tool_call(len(answer.tool_calls), call))
    # Only the last chunk counts the tokens.
    answer.input_tokens = int(chunk.get("prompt_eval_count") or 0)
    answer.output_tokens = int(chunk.get("eval_count") or 0)
    answer.total_tokens = answer.input_tokens + answer.output_tokens


def _tool_call(index: int, call: dict[str, Any]) -> ToolCall:
    function = call.get("function") or {}
    arguments = function.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            arguments = {}
    name = str(function.get("name", ""))
    return ToolCall(id=f"ollama_{index}_{name}", name=name, args=arguments if isinstance(arguments, dict) else {})
