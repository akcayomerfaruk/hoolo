"""Shows Gemini a picture and returns what it says about it."""

from __future__ import annotations

from typing import Any

from config.settings import Settings
from core.messages import msg
from providers.base import ProviderError
from providers.gemini_errors import classify_gemini_error


async def ask_about_picture(
    picture: bytes, mime_type: str, prompt: str, *, instructions: str = "", schema: Any = None
) -> str:
    """Tries the user's models in turn while one has no quota left. With a schema the answer is JSON."""
    from google import genai
    from google.genai import types

    settings = Settings.load()
    client = genai.Client(api_key=settings.gemini_api_key)
    config = types.GenerateContentConfig(
        system_instruction=instructions or None,
        response_mime_type="application/json" if schema else None,
        response_schema=schema,
    )
    contents: list[types.PartUnionDict] = [types.Part.from_bytes(data=picture, mime_type=mime_type), prompt]
    failure: ProviderError | None = None
    for model in settings.gemini_models:
        try:
            response = await client.aio.models.generate_content(model=model, contents=contents, config=config)
        except Exception as exc:  # noqa: BLE001 - classified here
            failure = classify_gemini_error(exc)
            if failure.code in {"quota_exceeded", "model_not_found"}:
                continue
            break
        return (response.text or "").strip()
    raise failure or ProviderError(msg("ai.unavailable"), code="model_not_found")
