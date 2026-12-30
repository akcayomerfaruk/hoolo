"""Summarises a finished conversation, so that the next ones can build on it."""

from __future__ import annotations

import contextlib
import logging
from typing import Any

from memory import sessions
from providers.base import LLMProvider

logger = logging.getLogger(__name__)


async def summarize_session(session_id: int, llm: LLMProvider | Any) -> str:
    """
    Oturum mesajlarını LLM ile özetle ve sessions tablosuna kaydet.
    Hata olursa sessizce yakalar ve boş dize döner.

    Args:
        session_id: Özetlenecek oturumun ID'si.
        llm: Konuşmayı özetlemek için kullanılacak LLM provider örneği.

    Returns:
        str: Üretilen özet metni veya hata durumunda boş dize.
    """
    try:
        messages = sessions.get_session_messages(session_id)
        if not messages:
            sessions.end_session(session_id, summary="")
            return ""

        valid_messages = [
            f"{m['role'].upper()}: {m['content']}"
            for m in messages
            if m.get("content") and isinstance(m["content"], str)
        ]

        if not valid_messages:
            sessions.end_session(session_id, summary="")
            return ""

        formatted = "\n".join(valid_messages)

        summary_prompt = (
            "Bu konuşmayı 2-3 cümleyle özetle. Önemli kararlar, öğrenilen bilgiler ve görevleri vurgula. Türkçe yaz."
        )

        response = await llm.chat(
            system_prompt=summary_prompt,
            messages=[{"role": "user", "content": formatted}],
            tools=[],
        )

        summary = response.text.strip() if response and response.text else ""
        sessions.end_session(session_id, summary=summary)
        return summary
    except Exception:
        logger.warning("Oturum özetlenemedi.", exc_info=True)
        with contextlib.suppress(Exception):
            sessions.end_session(session_id, summary="")
        return ""
