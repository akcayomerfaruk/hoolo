"""Chat with a model that runs on this computer through Ollama."""

from __future__ import annotations

import copy
import json
import ssl
from typing import Any

import httpx

from core.messages import msg
from providers.base import LLMProvider, LLMResponse, ProviderError, ToolCall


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
    context_limit = 32_000

    def __init__(
        self,
        model: str = "llama3.2",
        base_url: str = "http://localhost:11434",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self._url = f"{base_url.rstrip('/')}/api/chat"
        # Local models may need minutes for the first answer while they load.
        self._client = client or local_client(base_url, httpx.Timeout(300, connect=5))

    async def chat(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        conversation = [{"role": "system", "content": system_prompt}] if system_prompt else []
        conversation += [
            {
                "role": "assistant" if item.get("role") == "assistant" else "user",
                "content": str(item.get("content") or ""),
            }
            for item in messages
        ]
        payload: dict[str, Any] = {"model": self.model, "messages": conversation, "stream": False}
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
        data = await self._post(payload)
        message = data.get("message") or {}
        input_tokens = int(data.get("prompt_eval_count") or 0)
        output_tokens = int(data.get("eval_count") or 0)
        return LLMResponse(
            text=str(message.get("content") or ""),
            tool_calls=[_tool_call(index, call) for index, call in enumerate(message.get("tool_calls") or [])],
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
        )

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self._client.post(self._url, json=payload)
            if response.status_code == 404:
                raise ProviderError(msg("provider.ollama.no_model", model=self.model), code="model_not_found")
            if response.status_code == 400 and "does not support tools" in response.text and "tools" in payload:
                return await self._post({key: value for key, value in payload.items() if key != "tools"})
            response.raise_for_status()
            data = response.json()
        except httpx.TimeoutException as exc:
            raise ProviderError(msg("ai.local_timeout"), code="service_unavailable", retryable=True) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(msg("provider.ollama.offline"), code="service_unavailable", retryable=True) from exc
        return data if isinstance(data, dict) else {}

    async def close(self) -> None:
        await self._client.aclose()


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
