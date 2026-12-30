"""Builds the providers the settings ask for.

Each one is imported only when it is chosen, because some bring large libraries along.
"""

from __future__ import annotations

from importlib.util import find_spec

from config.settings import Settings
from providers.base import LLMProvider, STTProvider, TTSProvider


def create_llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "ollama":
        from providers.llm.ollama import OllamaProvider

        return OllamaProvider(settings.ollama_model, settings.ollama_base_url, settings.ollama_context)
    if settings.has_gemini_key():
        from providers.llm.gemini_flash import GeminiFlashProvider

        return GeminiFlashProvider(settings.gemini_api_key, settings.gemini_model, settings.gemini_models[1:])
    from providers.llm.unconfigured import UnconfiguredLLM

    return UnconfiguredLLM()


def create_stt(settings: Settings) -> STTProvider:
    if settings.stt_provider == "vosk":
        from providers.stt.vosk_provider import VoskSTT

        return VoskSTT(model_path=str(settings.resolved_vosk_model_path))
    from providers.stt.gemini_provider import GeminiSTT

    return GeminiSTT(settings.gemini_api_key, settings.gemini_models, settings.language)


def create_tts(settings: Settings) -> TTSProvider:
    if settings.tts_provider == "edge_tts" and find_spec("edge_tts") and find_spec("pygame"):
        from providers.tts.edge_tts_provider import EdgeTTSProvider

        return EdgeTTSProvider(settings.edge_tts_voice)
    from providers.tts.windows_provider import WindowsTTS

    return WindowsTTS(voice_id=settings.windows_voice, language=settings.language)
