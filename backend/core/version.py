"""The version of this program, and whether a newer one was published."""

from __future__ import annotations

import re
from typing import Any

import httpx

from core.messages import text

VERSION = "1.0.0"
REPOSITORY = "akcayomerfaruk/hoolo"
_LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"


class UpdateCheckFailed(RuntimeError):
    pass


def parse(version: str) -> tuple[int, int, int] | None:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


async def check_for_update(client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    """Ask GitHub for the latest release. Nothing is downloaded or installed."""
    owned = client or httpx.AsyncClient(timeout=10, headers={"User-Agent": "Hoolo"})
    try:
        response = await owned.get(_LATEST, headers={"Accept": "application/vnd.github+json"})
        if response.status_code == 404:
            return {"current": VERSION, "latest": None, "available": False, "url": None}
        response.raise_for_status()
        release = response.json()
        latest = parse(str(release["tag_name"]))
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise UpdateCheckFailed(
            text("Yeni sürüm denetlenemedi. İnternet bağlantını kontrol et.", "Could not check for a new version.")
        ) from exc
    finally:
        if client is None:
            await owned.aclose()
    current = parse(VERSION) or (0, 0, 0)
    name = ".".join(map(str, latest)) if latest else None
    available = bool(latest and latest > current)
    # The address is built here, so a changed answer can never lead somewhere else.
    url = f"https://github.com/{REPOSITORY}/releases/tag/{release['tag_name']}" if available else None
    return {"current": VERSION, "latest": name, "available": available, "url": url}
