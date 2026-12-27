"""Comparing words the way people type them: without case, accents or Turkish i issues."""

from __future__ import annotations

import re
import unicodedata


def fold(value: str) -> str:
    """`İNDİRİLENLER`, `indirilenler` and `Indirilenler` become the same text."""
    text = value.casefold().replace("ı", "i")
    return "".join(char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char))


def normalize(value: str) -> str:
    """Folded words separated by single spaces, without punctuation."""
    return " ".join(re.sub(r"[^\w+#]+", " ", fold(value)).split())
