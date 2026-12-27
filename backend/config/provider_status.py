"""Provider choices, their readiness and the non-secret state of every connection."""

from __future__ import annotations

import asyncio
import importlib.util
import ssl
from pathlib import Path
from typing import Any, NamedTuple

import httpx

from config.settings import CONFIG_DIR, LIVE_GEMINI_MODELS, Settings
from core.messages import msg
from core.secret_store import json_secret_available
from core.spotify_auth import spotify_connection_snapshot
from providers.tts.windows_provider import choose_voice, list_voices


class Readiness(NamedTuple):
    status: str
    detail: str
    can_select: bool


PROVIDER_CATALOG: dict[str, tuple[tuple[str, str], ...]] = {
    # kind: (provider id, message key)
    "llm": (("gemini_flash", "provider.gemini"), ("ollama", "provider.ollama")),
    "stt": (("gemini", "provider.stt_gemini"), ("vosk", "provider.vosk")),
    "tts": (("windows", "provider.windows"), ("edge_tts", "provider.edge_tts")),
}


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


# The models found at each address; None when nothing answered there.
_ollama_models: dict[str, set[str] | None] = {}


async def look_for_ollama(settings: Settings) -> None:
    """Ask Ollama for its models. The answer is kept until someone looks again."""
    names: set[str] | None
    try:
        # Windows waits long for a closed local port; a running Ollama accepts at once.
        # Ollama is plain http on this computer. Loading the certificates takes most of a second and
        # would hold up every request, so none are loaded; https would be refused.
        no_certificates = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        timeout = httpx.Timeout(2.0, connect=0.5)
        async with httpx.AsyncClient(timeout=timeout, trust_env=False, verify=no_certificates) as client:
            response = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
            response.raise_for_status()
            data = response.json()
        names = {str(model.get("name") or model.get("model") or "") for model in data.get("models", [])}
    except (httpx.HTTPError, ValueError, AttributeError):
        names = None
    _ollama_models[settings.ollama_base_url] = names


async def _ollama_readiness(settings: Settings) -> Readiness:
    if settings.ollama_base_url not in _ollama_models:
        await look_for_ollama(settings)
    names = _ollama_models[settings.ollama_base_url]
    if names is None:
        return Readiness("service_unavailable", msg("provider.ollama.offline"), False)
    model = settings.ollama_model
    if model not in names and f"{model}:latest" not in names:
        return Readiness("model_missing", msg("provider.ollama.no_model", model=model), False)
    return Readiness("ready", msg("provider.ollama.ready", model=model), True)


def _gemini_readiness(settings: Settings) -> Readiness:
    if not settings.has_gemini_key():
        return Readiness("missing_config", msg("provider.gemini.no_key"), False)
    return Readiness("ready", msg("provider.gemini.ready", model=settings.gemini_model), True)


def _vosk_readiness(settings: Settings) -> Readiness:
    if not _module_available("vosk"):
        return Readiness("missing_dependency", msg("provider.not_installed"), False)
    if not settings.resolved_vosk_model_path.is_dir():
        return Readiness("model_missing", msg("provider.vosk.no_model"), False)
    return Readiness("ready", msg("provider.vosk.ready"), True)


def _windows_voice_readiness(settings: Settings) -> Readiness:
    voices = list_voices()
    chosen = choose_voice(voices, settings.windows_voice, settings.language)
    if chosen is None:
        return Readiness("missing_config", msg("speech.no_voice"), False)
    name = next(voice["name"] for voice in voices if voice["id"] == chosen)
    return Readiness("ready", msg("provider.windows.ready", voice=name), True)


def _edge_readiness(settings: Settings) -> Readiness:
    if not (_module_available("edge_tts") and _module_available("pygame")):
        return Readiness("missing_dependency", msg("provider.not_installed"), False)
    return Readiness("ready", msg("provider.edge_tts.ready", voice=settings.edge_tts_voice), True)


async def build_provider_settings_snapshot(
    settings: Settings,
    active_selections: dict[str, str] | None = None,
    active_gemini_model: str | None = None,
) -> dict[str, Any]:
    """Return provider choices and readiness without exposing credential values."""
    configured = {
        "llm": settings.llm_provider,
        "stt": settings.stt_provider,
        "tts": settings.tts_provider,
    }
    active = active_selections or configured
    readiness: dict[tuple[str, str], Readiness] = {
        ("llm", "gemini_flash"): _gemini_readiness(settings),
        ("llm", "ollama"): await _ollama_readiness(settings),
        ("stt", "gemini"): _gemini_readiness(settings),
        ("stt", "vosk"): _vosk_readiness(settings),
        ("tts", "windows"): await asyncio.to_thread(_windows_voice_readiness, settings),
        ("tts", "edge_tts"): _edge_readiness(settings),
    }
    groups = {
        kind: [
            {
                "id": provider_id,
                "label": msg(key),
                "description": msg(f"{key}.about"),
                **readiness[(kind, provider_id)]._asdict(),
                "selected": configured[kind] == provider_id,
                "active": active[kind] == provider_id,
            }
            for provider_id, key in catalog
            # The unofficial voice is only offered where someone installed it.
            if provider_id != "edge_tts" or readiness[(kind, provider_id)].can_select
        ]
        for kind, catalog in PROVIDER_CATALOG.items()
    }

    models = settings.gemini_models
    google_credentials = settings.google_calendar_creds.strip()
    return {
        "configured": configured,
        "active": active,
        "restart_required": configured != active,
        "credentials": {
            "gemini_api_key": {"configured": settings.has_gemini_key()},
            "spotify": spotify_connection_snapshot(settings),
            "google_workspace": {
                "configured": bool(google_credentials),
                "credentials_ready": bool(google_credentials)
                and await asyncio.to_thread(Path(google_credentials).is_file),
                "dependency_ready": _module_available("googleapiclient") and _module_available("google_auth_oauthlib"),
                "calendar_connected": json_secret_available(
                    "google-calendar-oauth-token", CONFIG_DIR / "google_token.json"
                ),
                "gmail_connected": json_secret_available("gmail-oauth-token", CONFIG_DIR / "gmail_token.json"),
            },
        },
        "gemini_models": {
            "primary": settings.gemini_model,
            "fallbacks": models[1:],
            "active": active_gemini_model if active_gemini_model in models else settings.gemini_model,
        },
        "gemini_live_models": {
            "primary": settings.gemini_live_models[0],
            "fallbacks": settings.gemini_live_models[1:],
            "available": list(LIVE_GEMINI_MODELS),
            "auto_fallback": settings.gemini_live_auto_fallback,
        },
        "alarm": {
            "sound_enabled": settings.alarm_sound_enabled,
            "snooze_minutes": settings.alarm_snooze_minutes,
        },
        "groups": groups,
    }
