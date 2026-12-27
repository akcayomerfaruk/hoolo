"""Turns a formatted chat answer into something pleasant to listen to."""

from __future__ import annotations

import re

from core.messages import current_language

MAX_SPOKEN_CHARACTERS = 3_000


def speakable_text(markdown: str) -> str:
    """Drop code, link targets and Markdown marks; keep the sentences."""
    text = re.sub(r"```.*?(```|\Z)", " ", markdown, flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?m)^\s*(#{1,6}|>|[-*+]|\d+\.)\s+", "", text)
    text = re.sub(r"(?m)^\s*\|?[\s:|-]{3,}\|?\s*$", "", text)
    text = re.sub(r"[*_`~|]", "", text)
    if current_language() == "tr":
        # A Turkish voice reads the name letter by letter.
        text = re.sub(r"\bHoolo\b", "Hulo", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    if len(text) <= MAX_SPOKEN_CHARACTERS:
        return text
    shortened = text[:MAX_SPOKEN_CHARACTERS]
    end = max(shortened.rfind(mark) for mark in ".!?\n")
    return shortened[: end + 1] if end > 0 else shortened
