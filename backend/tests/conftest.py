from __future__ import annotations

import atexit
import logging
import os
import shutil
import sys
import tempfile
import types
from collections.abc import Iterator
from pathlib import Path

# Must run before any Hoolo module is imported: tests never see the real settings,
# database or Windows credentials of the person who runs them.
_ISOLATED_DATA = tempfile.mkdtemp(prefix="hoolo-tests-")
os.environ["HOOLO_DATA_DIR"] = _ISOLATED_DATA


@atexit.register
def _remove_isolated_data() -> None:
    logging.shutdown()  # Windows does not delete a log file that is still open.
    shutil.rmtree(_ISOLATED_DATA, ignore_errors=True)


os.environ["HOOLO_LOG_DIR"] = _ISOLATED_DATA
os.environ["HOOLO_CREDENTIAL_PREFIX"] = f"Hoolo-Tests-{os.getpid()}/"


class _SilentAudio(types.ModuleType):
    """Automated tests must never open a microphone or make a sound."""

    paInt16 = 8

    class PyAudio:
        def __init__(self) -> None:
            raise OSError("Audio devices are disabled in tests")


sys.modules["pyaudio"] = _SilentAudio("pyaudio")

import pytest  # noqa: E402

import memory.db as db_module  # noqa: E402
from desktop import input_devices  # noqa: E402


@pytest.fixture(autouse=True)
def no_real_input(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever runs the tests is using this keyboard and mouse."""

    def refuse(*_arguments: object) -> None:
        raise AssertionError("A test tried to use the real keyboard or mouse")

    monkeypatch.setattr(input_devices, "_send", refuse)
    monkeypatch.setattr(input_devices, "_set_cursor", refuse)


@pytest.fixture
def isolated_db(tmp_path: Path) -> Iterator[Path]:
    """Point all real memory/session helpers at a disposable migrated SQLite file."""
    existing = getattr(db_module._local, "conn", None)
    if existing is not None:
        existing.close()
        delattr(db_module._local, "conn")

    original_override = db_module._db_path_override
    original_initialized = db_module._initialized
    path = tmp_path / "hoolo-test.db"
    db_module._db_path_override = path
    db_module._initialized = False
    db_module.init_db(path)
    try:
        yield path
    finally:
        connection = getattr(db_module._local, "conn", None)
        if connection is not None:
            connection.close()
            delattr(db_module._local, "conn")
        db_module._db_path_override = original_override
        db_module._initialized = original_initialized
