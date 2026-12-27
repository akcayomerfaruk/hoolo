"""Spotify OAuth lifecycle and non-secret connection readiness."""

from __future__ import annotations

import secrets
import threading
import time
from typing import Any
from urllib.parse import urlparse

from config.settings import CONFIG_DIR, Settings
from core.messages import text
from core.secret_store import json_secret_available, read_json_secret, write_json_secret

try:
    import spotipy
    from spotipy.cache_handler import CacheHandler
    from spotipy.oauth2 import SpotifyOAuth

    SPOTIPY_AVAILABLE = True
except ImportError:
    spotipy = None
    CacheHandler = object
    SpotifyOAuth = None
    SPOTIPY_AVAILABLE = False


SPOTIFY_SCOPES = "user-modify-playback-state user-read-playback-state"
SPOTIFY_TOKEN_PATH = CONFIG_DIR / "spotify_token.json"
SPOTIFY_TOKEN_SECRET = "spotify-oauth-token"  # noqa: S105 - the name of the vault entry
SPOTIFY_REDIRECT_URI = "http://127.0.0.1:8555/spotify/callback"
MAX_PENDING_STATES = 32
_pending_states: dict[str, float] = {}
_pending_states_lock = threading.Lock()


class CredentialCacheHandler(CacheHandler):
    def get_cached_token(self) -> dict[str, Any] | None:
        return read_json_secret(SPOTIFY_TOKEN_SECRET, SPOTIFY_TOKEN_PATH)

    def save_token_to_cache(self, token_info: Any) -> None:
        if not isinstance(token_info, dict):
            raise ValueError("Spotify token yanıtı nesne olmalı.")
        write_json_secret(SPOTIFY_TOKEN_SECRET, token_info)


def _cache_handler() -> Any:
    if not SPOTIPY_AVAILABLE:
        raise RuntimeError(
            text("Spotify desteği için spotipy paketi kurulu değil.", "Spotify is not part of this version.")
        )
    return CredentialCacheHandler()


def _oauth(settings: Settings, *, show_dialog: bool = False) -> Any:
    if not settings.has_spotify():
        raise RuntimeError(
            text(
                "Spotify Client ID ve Client Secret ayarlı değil.",
                "The Spotify Client ID and Client Secret are not set.",
            )
        )
    if SpotifyOAuth is None:
        raise RuntimeError(
            text("Spotify desteği için spotipy paketi kurulu değil.", "Spotify is not part of this version.")
        )
    if settings.spotify_redirect_uri != SPOTIFY_REDIRECT_URI:
        raise RuntimeError(
            text(
                f"Spotify yönlendirme adresi tam olarak {SPOTIFY_REDIRECT_URI} olmalı.",
                f"The Spotify redirect address must be exactly {SPOTIFY_REDIRECT_URI}.",
            )
        )
    return SpotifyOAuth(
        client_id=settings.spotify_client_id,
        client_secret=settings.spotify_client_secret,
        redirect_uri=settings.spotify_redirect_uri,
        scope=SPOTIFY_SCOPES,
        cache_handler=_cache_handler(),
        open_browser=False,
        show_dialog=show_dialog,
    )


def spotify_connection_snapshot(settings: Settings) -> dict[str, Any]:
    configured = settings.has_spotify()
    token_cached = json_secret_available(SPOTIFY_TOKEN_SECRET, SPOTIFY_TOKEN_PATH)

    connected = configured and SPOTIPY_AVAILABLE and token_cached
    if not configured:
        detail = text("Önce Client ID ve Client Secret kaydedilmeli.", "Save the Client ID and Client Secret first.")
    elif not SPOTIPY_AVAILABLE:
        detail = text("Spotify bu sürümde kurulu değil.", "Spotify is not part of this version.")
    elif connected:
        detail = text("Bağlı. Müziği sohbetten yönetebilirsin.", "Connected. You can control music from the chat.")
    else:
        detail = text("Hesabını tarayıcıda bir kez onayla.", "Approve your account once in the browser.")
    return {
        "configured": configured,
        "dependency_ready": SPOTIPY_AVAILABLE,
        "connected": connected,
        "detail": detail,
        "redirect_uri": settings.spotify_redirect_uri,
    }


def begin_spotify_authorization(settings: Settings, *, show_dialog: bool = False) -> str:
    oauth = _oauth(settings, show_dialog=show_dialog)
    now = time.monotonic()
    state = secrets.token_urlsafe(32)
    with _pending_states_lock:
        for pending_state, expires_at in list(_pending_states.items()):
            if expires_at <= now:
                _pending_states.pop(pending_state, None)
        while len(_pending_states) >= MAX_PENDING_STATES:
            _pending_states.pop(next(iter(_pending_states)))
        _pending_states[state] = now + 300
    try:
        authorization_url = str(oauth.get_authorize_url(state=state))
        parsed = urlparse(authorization_url)
        if parsed.scheme != "https" or parsed.hostname != "accounts.spotify.com":
            raise RuntimeError(
                text(
                    "Spotify güvenli yetkilendirme adresi üretilemedi.",
                    "The Spotify sign-in page could not be prepared.",
                )
            )
        return authorization_url
    except Exception:
        with _pending_states_lock:
            _pending_states.pop(state, None)
        raise


def complete_spotify_authorization(settings: Settings, *, code: str, state: str) -> None:
    with _pending_states_lock:
        expires_at = _pending_states.pop(state, None)
    if expires_at is None or expires_at <= time.monotonic():
        raise ValueError(
            text(
                "Spotify bağlantı isteği geçersiz veya süresi dolmuş.",
                "The Spotify connection request is invalid or has expired.",
            )
        )
    token = _oauth(settings).get_access_token(code, as_dict=True, check_cache=False)
    if not isinstance(token, dict) or not token.get("access_token"):
        raise RuntimeError(text("Spotify erişim anahtarı alınamadı.", "Spotify did not grant access."))


def create_spotify_client(settings: Settings) -> Any:
    if spotipy is None:
        raise RuntimeError(
            text("Spotify desteği için spotipy paketi kurulu değil.", "Spotify is not part of this version.")
        )
    return spotipy.Spotify(auth_manager=_oauth(settings))


def cancel_spotify_authorization(state: str | None) -> None:
    if state:
        with _pending_states_lock:
            _pending_states.pop(state, None)


def reset_pending_spotify_states() -> None:
    """Test and shutdown helper; cached user tokens are intentionally preserved."""
    with _pending_states_lock:
        _pending_states.clear()
