"""
providers/__init__.py — Provider Registry.

Yeni provider eklemek için:
    from providers import register_provider
    from providers.base import LLMProvider

    @register_provider('llm', 'my_model')
    class MyModel(LLMProvider):
        ...

Kullanım:
    from providers import create_provider
    llm = create_provider('llm', 'gemini_flash', api_key='...')
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

_REGISTRY: dict[str, dict[str, type[Any]]] = {
    "llm": {},
    "stt": {},
    "tts": {},
}


_loaded = False


def register_provider(kind: str, name: str) -> Callable[[type[Any]], type[Any]]:
    """
    Decorator — provider sınıfını registry'ye kaydeder.

    Args:
        kind: 'llm' | 'stt' | 'tts'
        name: Provider tanımlayıcısı ('gemini_flash', 'ollama', ...)
    """

    def decorator(cls: type[Any]) -> type[Any]:
        if kind not in _REGISTRY:
            _REGISTRY[kind] = {}
        _REGISTRY[kind][name] = cls
        return cls

    return decorator


def create_provider(kind: str, name: str, **kwargs: Any) -> Any:
    """
    Factory — provider örneği oluşturur.

    Raises:
        ValueError: Provider bulunamazsa, mevcut seçenekleri listeler.
    """
    _ensure_loaded()
    cls = _REGISTRY.get(kind, {}).get(name)
    if cls is None:
        available = list(_REGISTRY.get(kind, {}).keys())
        raise ValueError(
            f"'{name}' {kind} provider bulunamadı. Mevcut seçenekler: {available or ['henüz yüklü değil']}"
        )
    return cls(**kwargs)


def list_providers(kind: str) -> list[str]:
    """Belirli türdeki kayıtlı provider isimlerini listele."""
    _ensure_loaded()
    return list(_REGISTRY.get(kind, {}).keys())


def _ensure_loaded() -> None:
    """Tüm provider modüllerini lazy-load et."""
    global _loaded
    if not _loaded:
        _loaded = True
        _load_all_providers()


def _load_all_providers() -> None:
    """providers/llm, stt, tts altındaki tüm modülleri import et."""
    import providers.llm
    import providers.stt
    import providers.tts

    for pkg in (providers.llm, providers.stt, providers.tts):
        for _, module_name, _ in pkgutil.iter_modules(pkg.__path__):
            if not module_name.startswith("_"):
                try:
                    importlib.import_module(f"{pkg.__name__}.{module_name}")
                except ImportError as exc:
                    logger.info("%s sağlayıcısı kullanılamıyor: %s", module_name, exc)
