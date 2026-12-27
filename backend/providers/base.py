"""
providers/base.py — Abstract provider interface'leri.

Tüm LLM, STT ve TTS provider'ları bu sınıflardan türer.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

# ── LLM ────────────────────────────────────────────────────────────────────


@dataclass
class ToolCall:
    """LLM tarafından istenen tool çağrısı."""

    id: str
    name: str
    args: dict[str, Any]


@dataclass
class LLMResponse:
    """LLM'in döndürdüğü yanıt."""

    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0

    @property
    def has_tool_calls(self) -> bool:
        return bool(self.tool_calls)


class ProviderError(RuntimeError):
    """Kullanıcıya güvenle gösterilebilen, sınıflandırılmış provider hatası."""

    def __init__(self, message: str, *, code: str = "provider_error", retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class STTNoInput(Exception):
    """A normal capture completed without usable speech."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class LLMProvider(ABC):
    """Tüm LLM backend'lerinin uyması gereken arayüz."""

    name: str = ""
    context_limit: int = 100_000  # token

    @abstractmethod
    async def chat(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        """
        Bir tur konuşma yap.

        Args:
            system_prompt: Sistem talimatları.
            messages: [{"role": "user"|"assistant", "content": str}]
            tools: Gemini uyumlu JSON şema listesi.

        Returns:
            LLMResponse — metin yanıtı ve/veya tool call listesi.
        """
        ...

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r})"


# ── STT ────────────────────────────────────────────────────────────────────


class STTProvider(ABC):
    """Sesli giriş (Ses → Metin) provider arayüzü."""

    name: str = ""

    @abstractmethod
    async def listen_once(self) -> str | None:
        """
        Mikrofonu dinle, tek cümle yakala.

        Returns:
            Tanınan metin veya None (sessizlik/hata durumunda).
        """
        ...

    async def prepare(self) -> None:  # noqa: B027 - optional hook
        """Fail now, with a reason for the user, when transcribing cannot work."""

    async def transcribe(self, pcm: bytes) -> str:
        """The words in a recording of 16-bit samples at 16 kHz."""
        raise NotImplementedError(f"{self.__class__.__name__} kayıtları yazıya dökemiyor.")

    async def start_continuous(
        self,
        callback: Callable[[str], Awaitable[None] | None],
    ) -> None:
        """
        Sürekli dinleme modu.
        Her cümle tanındığında callback(text: str) çağrılır.
        """
        raise NotImplementedError(f"{self.__class__.__name__} sürekli dinleme desteklemiyor.")

    async def stop(self) -> None:  # noqa: B027 - optional hook
        """Dinlemeyi durdur."""

    def request_stop(self) -> None:  # noqa: B027 - optional hook
        """Finish the active one-shot capture while preserving recorded audio."""

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r})"


@runtime_checkable
class SwitchableModel(Protocol):
    """An AI provider whose model can change between two messages."""

    model: str
    fallback_models: list[str]


# ── TTS ────────────────────────────────────────────────────────────────────


class TTSProvider(ABC):
    """Sesli çıkış (Metin → Ses) provider arayüzü."""

    name: str = ""

    @abstractmethod
    async def speak(self, text: str) -> None:
        """
        Metni seslendir. Oynatma bitene kadar bekle.

        Args:
            text: Seslendirilecek metin.
        """
        ...

    async def stop(self) -> None:  # noqa: B027 - optional hook
        """Konuşmayı kes."""

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r})"
