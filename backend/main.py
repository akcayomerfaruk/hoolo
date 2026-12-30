"""Starts Hoolo's local backend: the agent on its own thread and the API server."""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import logging
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import uvicorn

from api.server import app, configure_provider_runtime, configure_shutdown
from config.settings import CONFIG_DIR, ENV_PATH, Settings
from core.agent import HooloAgent
from core.agent_bridge import AgentBridge
from core.ask import ask
from core.bus import bus
from core.logging_config import configure_logging
from core.messages import msg, set_language
from core.runtime_paths import log_root
from memory.db import init_db, needs_migration
from memory.maintenance import apply_pending
from memory.recovery import create_verified_backup, prepare_database

logger = logging.getLogger(__name__)

DEFAULT_PORT = 8555
STOP_TIMEOUT_SECONDS = 20


def server_port() -> int:
    raw = os.getenv("HOOLO_PORT", "")
    return int(raw) if raw.isdigit() and 1024 <= int(raw) <= 65535 else DEFAULT_PORT


def back_up(path: Path) -> None:
    logger.info("Başlangıç yedeği: %s", create_verified_backup(path))


def back_up_in_background(path: Path) -> None:
    """Copying takes longer the more there is to keep, and nobody should wait for it."""

    def run() -> None:
        try:
            back_up(path)
        except Exception:
            logger.exception("Başlangıç yedeği alınamadı.")

    threading.Thread(target=run, name="HooloBackup").start()


def prepare_storage(settings: Settings) -> None:
    applied = apply_pending(CONFIG_DIR, settings.db_path, ENV_PATH)
    if applied:
        logger.info("Bekleyen veri işlemi tamamlandı: %s", applied)
    recovery = prepare_database(settings.db_path)
    if recovery.restored_from:
        logger.warning(
            "Bozuk veritabanı yedekten geri yüklendi: backup=%s quarantine=%s",
            recovery.restored_from,
            recovery.quarantined_to,
        )
    changing = needs_migration(settings.db_path)
    existing = settings.db_path.exists()
    if changing:  # An update can always be taken back.
        back_up(settings.db_path)
    init_db(settings.db_path)
    if existing and not changing:
        back_up_in_background(settings.db_path)


def run_agent(agent: HooloAgent, loop: asyncio.AbstractEventLoop) -> None:
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(agent.start())
    except Exception:
        logger.exception("Asistan beklenmedik biçimde durdu.")
        bus.emit("message.system", content=msg("agent.stopped"), level="error")
    finally:
        loop.run_until_complete(agent.stop())
        loop.close()


def stop_with_parent(stop: Callable[[], None]) -> None:
    """Without its window Hoolo has no use: do not keep the port and the database after a crash."""
    raw = os.getenv("HOOLO_PARENT_PID", "")
    if sys.platform != "win32" or not raw.isdigit():
        return
    synchronize, forever = 0x00100000, 0xFFFFFFFF
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    parent = kernel32.OpenProcess(synchronize, False, int(raw))

    def wait() -> None:
        if parent:
            kernel32.WaitForSingleObject(parent, forever)
        logger.warning("Hoolo penceresi kapandı, arka plan hizmeti duruyor.")
        stop()

    threading.Thread(target=wait, daemon=True, name="HooloParentWatch").start()


def use_real_pixels() -> None:
    """Without this Windows reports scaled sizes, which blurs screen text recognition."""
    if sys.platform == "win32":
        with contextlib.suppress(AttributeError, OSError):
            ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))


def main() -> None:
    use_real_pixels()
    migrated = Settings.migrate_legacy_secrets()
    settings = Settings.load()
    set_language(settings.language)
    configure_logging(log_root(), debug=settings.debug_mode)
    configure_provider_runtime(settings)
    if migrated:
        logger.info("Eski düz metin kayıtları Windows kasasına taşındı: %s", len(migrated))
    prepare_storage(settings)

    agent = HooloAgent(settings)
    loop = asyncio.new_event_loop()
    bus.set_loop(loop)
    AgentBridge(agent, loop, bus).connect()
    ask.connect(agent.answer_once, loop)
    agent_thread = threading.Thread(target=run_agent, args=(agent, loop), daemon=True, name="HooloAgent")
    agent_thread.start()

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=server_port(),
            log_level="debug" if settings.debug_mode else "info",
            log_config=None,
        )
    )

    def stop_server() -> None:
        server.should_exit = True

    configure_shutdown(stop_server)
    stop_with_parent(stop_server)
    try:
        server.run()
    finally:
        configure_shutdown(None)
        if loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(agent.stop(), loop).result(timeout=STOP_TIMEOUT_SECONDS)
            except Exception:
                logger.exception("Asistan düzgün kapatılamadı.")
        agent_thread.join(timeout=STOP_TIMEOUT_SECONDS)


if __name__ == "__main__":
    main()
