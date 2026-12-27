"""FastAPI application: health, shutdown, Spotify callback and the WebSocket."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from html import escape

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from api.connection import manager
from api.events import connect_events
from api.handlers import router
from api.handlers.live import live_sessions
from api.runtime import configure_provider_runtime, configure_shutdown, provider_snapshot, state
from config.settings import Settings
from core.bus import bus
from core.messages import current_language, msg
from core.security import valid_auth_message, valid_bearer_token
from core.spotify_auth import cancel_spotify_authorization, complete_spotify_authorization

logger = logging.getLogger(__name__)

ALLOWED_ORIGINS = {
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "file://",
}
MAX_MESSAGE_SIZE = 256_000
AUTH_TIMEOUT_SECONDS = 5

__all__ = ["app", "configure_provider_runtime", "configure_shutdown"]


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    manager.set_loop(asyncio.get_running_loop())
    yield
    manager.set_loop(None)


app = FastAPI(title="Hoolo API", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(ALLOWED_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["Content-Type"],
)
connect_events(bus)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "instance_id": os.getenv("HOOLO_INSTANCE_ID", "")}


@app.get("/spotify/callback", response_class=HTMLResponse)
async def spotify_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> HTMLResponse:
    """Complete the browser OAuth handoff using a short-lived CSRF state."""
    message, succeeded = await _finish_spotify_authorization(code, state, error)
    await manager.broadcast(
        {
            "type": "spotify.auth.updated" if succeeded else "spotify.auth.error",
            "payload": {"message": message, **await provider_snapshot(Settings.load())},
        }
    )
    return HTMLResponse(_callback_page(message, succeeded), status_code=200 if succeeded else 400)


async def _finish_spotify_authorization(
    code: str | None,
    csrf_state: str | None,
    error: str | None,
) -> tuple[str, bool]:
    if error:
        cancel_spotify_authorization(csrf_state)
        return msg("spotify.denied"), False
    if not code or not csrf_state:
        return msg("spotify.incomplete"), False
    try:
        await asyncio.to_thread(complete_spotify_authorization, Settings.load(), code=code, state=csrf_state)
    except Exception:
        logger.exception("Spotify OAuth callback tamamlanamadı.")
        return msg("spotify.incomplete"), False
    return msg("spotify.connected"), True


def _callback_page(message: str, succeeded: bool) -> str:
    color = "#72b89e" if succeeded else "#e57979"
    return (
        f"<!doctype html><html lang='{current_language()}'><meta charset='utf-8'><title>Hoolo · Spotify</title>"
        "<body style='margin:0;display:grid;place-items:center;min-height:100vh;background:#0c1420;"
        "color:#edf3f4;font:16px Segoe UI,sans-serif'><main style='max-width:520px;padding:32px;"
        "border:1px solid rgba(189,213,220,.2);border-radius:20px;background:#172536;text-align:center'>"
        f"<h1 style='color:{color}'>Hoolo · Spotify</h1><p>{escape(message)}</p></main></body></html>"
    )


@app.post("/shutdown", status_code=status.HTTP_202_ACCEPTED)
async def shutdown_backend(authorization: str | None = Header(default=None)) -> dict[str, str]:
    """End the backend gracefully; only the owning window knows the token."""
    if not valid_bearer_token(authorization, Settings.load().websocket_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    if state.shutdown is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Shutdown handler is not configured",
        )
    logger.info("Güvenli kapatma isteği alındı.")
    state.shutdown()
    return {"status": "shutting_down"}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    if websocket.headers.get("origin") not in ALLOWED_ORIGINS:
        await websocket.close(code=1008, reason="Origin not allowed")
        return
    await websocket.accept()
    try:
        if await _authenticate(websocket):
            await manager.connect(websocket)
            await manager.send(websocket, {"type": "auth.ok", "payload": {}})
            await _serve(websocket)
    except (WebSocketDisconnect, TimeoutError):
        pass
    except Exception:
        logger.exception("WebSocket error")
    finally:
        live_sessions.close_connection(websocket)
        manager.disconnect(websocket)


async def _authenticate(websocket: WebSocket) -> bool:
    expected_token = Settings.load().websocket_token
    if not expected_token:
        logger.error("WebSocket rejected: server token is not configured")
        await websocket.close(code=1011, reason="WebSocket token is not configured")
        return False
    raw = await asyncio.wait_for(websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS)
    if valid_auth_message(raw, expected_token):
        return True
    logger.warning("WebSocket rejected: authentication failed")
    await websocket.close(code=1008, reason="Authentication failed")
    return False


async def _serve(websocket: WebSocket) -> None:
    while True:
        raw = await websocket.receive_text()
        if len(raw) > MAX_MESSAGE_SIZE:
            await websocket.close(code=1009, reason="Message too large")
            return
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            message = None
        if not isinstance(message, dict):
            await manager.send(
                websocket,
                {
                    "type": "protocol.error",
                    "payload": {"message": "Message must be a JSON object"},
                },
            )
            continue
        await router.dispatch(websocket, message)
