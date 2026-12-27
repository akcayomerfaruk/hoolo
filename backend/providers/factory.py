"""Builds the providers the settings ask for."""

from __future__ import annotations

from typing import Any

from config.settings import Settings
from providers import create_provider
from providers.base import LLMProvider, STTProvider, TTSProvider


def create_llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "ollama":
        provider = create_provider("llm", "ollama", model=settings.ollama_model, base_url=settings.ollama_base_url)
    elif settings.has_gemini_key():
        provider = create_provider(
            "llm",
            "gemini_flash",
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            fallback_models=settings.gemini_models[1:],
        )
    else:
        provider = create_provider("llm", "unconfigured")
    return provider  # type: ignore[no-any-return]


def create_stt(settings: Settings) -> STTProvider:
    options: dict[str, Any]
    if settings.stt_provider == "vosk":
        options = {"model_path": str(settings.resolved_vosk_model_path)}
    else:
        options = {
            "api_key": settings.gemini_api_key,
            "models": settings.gemini_models,
            "language": settings.language,
        }
    return create_provider("stt", settings.stt_provider, **options)  # type: ignore[no-any-return]


def create_tts(settings: Settings) -> TTSProvider:
    from providers import list_providers

    if settings.tts_provider == "edge_tts" and "edge_tts" in list_providers("tts"):
        return create_provider("tts", "edge_tts", voice=settings.edge_tts_voice)  # type: ignore[no-any-return]
    return create_provider(  # type: ignore[no-any-return]
        "tts", "windows", voice_id=settings.windows_voice, language=settings.language
    )
