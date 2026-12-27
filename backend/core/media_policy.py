"""Deterministic platform fidelity rules for media tool calls."""

from __future__ import annotations

import re
from typing import Literal

MediaService = Literal["spotify", "youtube"]


def detect_requested_media_service(text: str) -> MediaService | None:
    """Return an explicitly named media platform; never infer one implicitly."""
    normalized = text.casefold()
    turkish_suffix = r"(?:['’]?(?:da|de|dan|den|ta|te|tan|ten|a|e|ı|i|u|ü|la|le))?"
    if re.search(rf"(?<!\w)spotify{turkish_suffix}(?!\w)", normalized):
        return "spotify"
    if re.search(rf"(?<!\w)(?:youtube|you\s*tube|yutub){turkish_suffix}(?!\w)", normalized):
        return "youtube"
    return None


def media_policy_denial(service: MediaService | None, tool_name: str) -> str | None:
    """Block cross-platform substitutions that the user did not request."""
    if service == "spotify" and tool_name == "play_youtube":
        return (
            "Medya platformu güvenlik kuralı: Kullanıcı Spotify istediği için YouTube açılamaz. "
            "Spotify kontrolü hazır değilse bunu açıkça belirt."
        )
    if service == "youtube" and tool_name == "spotify_control":
        return "Medya platformu güvenlik kuralı: Kullanıcı YouTube istediği için Spotify kullanılamaz."
    return None
