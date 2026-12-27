"""Reads text from pictures with the recogniser built into Windows."""

from __future__ import annotations

import re
from dataclasses import dataclass

from PIL import Image, ImageGrab

from core.messages import text
from desktop import DesktopError

_MAX_SIDE = 4000
_TAGS = {"tr": "tr", "en": "en-US"}
# Neither appears in the other languages people read here: "ç" or "de" would also fit French.
_TURKISH_LETTERS = re.compile("[ğĞşŞİ]")
_TURKISH_WORDS = re.compile(r"\b(?:ve|bir|bu|için|çok|gibi|daha|olarak|değil|mı)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Word:
    """A recognised word and where it stands in the picture."""

    text: str
    x: float
    y: float
    width: float
    height: float


Lines = list[list[Word]]


def plain(lines: Lines) -> str:
    return "\n".join(" ".join(word.text for word in line) for line in lines)


def looks_turkish(written: str) -> bool:
    """The Turkish recogniser sees dotless i's in English, but never these letters or words."""
    signs = len(_TURKISH_LETTERS.findall(written)) + 2 * len(_TURKISH_WORDS.findall(written))
    return signs * 40 >= max(40, len(written))


async def recognize_words(image: Image.Image, language: str = "") -> Lines:
    """The lines of text in a picture, word by word. The picture never leaves this computer.

    Each recogniser only knows the letters of its own language, so without a given
    language the Turkish reading decides which of the two is kept.
    """
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engines = {
        code: engine
        for code, tag in _TAGS.items()
        if language in {"", code} and (engine := OcrEngine.try_create_from_language(Language(tag)))
    }
    fallback = None if engines else OcrEngine.try_create_from_user_profile_languages()
    if not engines and fallback is None:
        raise DesktopError(
            text(
                "Windows yazı tanıma bu dilde kurulu değil. Windows dil ayarlarından ekleyebilirsin.",
                "Windows cannot read text in this language yet. Add it in the Windows language settings.",
            )
        )

    original_width = image.width
    limit = min(_MAX_SIDE, OcrEngine.max_image_dimension)
    if max(image.size) > limit:
        image = image.copy()
        image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    scale = original_width / image.width
    writer = DataWriter()
    red, green, blue, alpha = image.convert("RGBA").split()
    writer.write_bytes(Image.merge("RGBA", (blue, green, red, alpha)).tobytes())
    bitmap = SoftwareBitmap.create_copy_with_alpha_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height, BitmapAlphaMode.IGNORE
    )

    lines: Lines = []
    for code, engine in (engines or {"": fallback}).items():
        result = await engine.recognize_async(bitmap)
        lines = [
            [
                Word(
                    word.text,
                    word.bounding_rect.x * scale,
                    word.bounding_rect.y * scale,
                    word.bounding_rect.width * scale,
                    word.bounding_rect.height * scale,
                )
                for word in line.words
            ]
            for line in result.lines
        ]
        if code == "tr" and looks_turkish(plain(lines)):
            break
    return lines


async def recognize(image: Image.Image, language: str = "") -> str:
    return plain(await recognize_words(image, language))


async def read_screen(box: tuple[int, int, int, int] | None = None) -> str:
    return await recognize(ImageGrab.grab(bbox=box, all_screens=True))
