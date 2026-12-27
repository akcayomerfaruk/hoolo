"""Downloads and removes the offline speech recognition models."""

from __future__ import annotations

import hashlib
import logging
import shutil
import threading
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import httpx

from core.messages import msg

logger = logging.getLogger(__name__)

DOWNLOAD_BASE = "https://alphacephei.com/vosk/models"
MAX_UNPACKED_BYTES = 400 * 1024 * 1024


@dataclass(frozen=True)
class SpeechModel:
    language: str
    archive: str
    size: int
    sha256: str

    @property
    def url(self) -> str:
        return f"{DOWNLOAD_BASE}/{self.archive}.zip"


MODELS = {
    "tr": SpeechModel(
        "tr",
        "vosk-model-small-tr-0.3",
        36_855_784,
        "8c8d07cec1bce31add14967c16891c84152cdf76d391e33c08278119b9ea96e5",
    ),
    "en": SpeechModel(
        "en",
        "vosk-model-small-en-us-0.15",
        41_205_931,
        "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498",
    ),
}

ProgressCallback = Callable[[int, int], None]


class SpeechModelError(RuntimeError):
    pass


class DownloadCancelled(SpeechModelError):
    pass


class SpeechModelStore:
    def __init__(self, root: Path, *, client_factory: Callable[[], httpx.Client] | None = None) -> None:
        self._root = root
        self._client_factory = client_factory or (lambda: httpx.Client(timeout=30, follow_redirects=True))
        self._lock = threading.Lock()
        self._active: dict[str, threading.Event] = {}

    def path(self, language: str) -> Path:
        return self._root / f"vosk-{MODELS[language].language}"

    def list(self) -> list[dict[str, Any]]:
        return [
            {
                "language": model.language,
                "size_mb": round(model.size / 1_000_000),
                "installed": self.path(model.language).is_dir(),
                "downloading": model.language in self._active,
            }
            for model in MODELS.values()
        ]

    def download(self, language: str, on_progress: ProgressCallback) -> Path:
        """Fetch, verify and unpack; a partial model is never left behind."""
        model = MODELS[language]
        cancelled = threading.Event()
        with self._lock:
            if language in self._active:
                raise SpeechModelError(msg("speech.download_running"))
            self._active[language] = cancelled
        archive = self._root / f"{model.archive}.part"
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            self._fetch(model, archive, on_progress, cancelled)
            return self._unpack(model, archive)
        except httpx.HTTPError as exc:
            logger.warning("Ses modeli indirilemedi: %s", exc)
            raise SpeechModelError(msg("speech.download_failed")) from exc
        finally:
            archive.unlink(missing_ok=True)
            with self._lock:
                self._active.pop(language, None)

    def cancel(self, language: str) -> bool:
        with self._lock:
            event = self._active.get(language)
        if event is None:
            return False
        event.set()
        return True

    def cancel_all(self) -> None:
        with self._lock:
            for event in self._active.values():
                event.set()

    def delete(self, language: str) -> bool:
        path = self.path(language)
        if not path.is_dir():
            return False
        shutil.rmtree(path)
        return True

    def _fetch(
        self,
        model: SpeechModel,
        target: Path,
        on_progress: ProgressCallback,
        cancelled: threading.Event,
    ) -> None:
        digest = hashlib.sha256()
        received = reported = 0
        with self._client_factory() as client, client.stream("GET", model.url) as response, target.open("wb") as file:
            response.raise_for_status()
            for chunk in response.iter_bytes(256 * 1024):
                if cancelled.is_set():
                    raise DownloadCancelled
                received += len(chunk)
                if received > model.size:
                    break
                digest.update(chunk)
                file.write(chunk)
                percent = received * 100 // model.size
                if percent > reported:
                    reported = percent
                    on_progress(received, model.size)
        if received != model.size or digest.hexdigest() != model.sha256:
            raise SpeechModelError(msg("speech.download_corrupt"))

    def _unpack(self, model: SpeechModel, archive: Path) -> Path:
        staging = self._root / f"{model.archive}.unpacking"
        destination = self.path(model.language)
        shutil.rmtree(staging, ignore_errors=True)
        try:
            with zipfile.ZipFile(archive) as bundle:
                if sum(item.file_size for item in bundle.infolist()) > MAX_UNPACKED_BYTES:
                    raise SpeechModelError(msg("speech.download_corrupt"))
                for item in bundle.infolist():
                    parts = PurePosixPath(item.filename).parts
                    if not parts or parts[0] != model.archive or ".." in parts or ":" in item.filename:
                        raise SpeechModelError(msg("speech.download_corrupt"))
                bundle.extractall(staging)
            shutil.rmtree(destination, ignore_errors=True)
            (staging / model.archive).replace(destination)
            return destination
        finally:
            shutil.rmtree(staging, ignore_errors=True)
