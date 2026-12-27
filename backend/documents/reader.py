"""Turns PDF, Office, web and plain text files into text for the assistant."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from html.parser import HTMLParser
from pathlib import Path

from core.messages import text

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 200 * 1024 * 1024
MAX_PAGES = 1000

PLAIN = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl", ".log", ".xml", ".yaml", ".yml", ".toml", ".ini",
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb", ".php",
    ".swift", ".kt", ".sql", ".sh", ".ps1", ".bat", ".css", ".scss", ".tex", ".srt", ".vtt",
}  # fmt: skip
IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff"}


class DocumentError(ValueError):
    """The file cannot be used; the text says why."""


def _decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if b"\0" in raw[:4096]:
        raise DocumentError(text("Bu dosya metin içermiyor.", "This file does not contain text."))
    for encoding in ("utf-8-sig", "cp1254"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _pdf(path: Path) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentError(text("Bu PDF parolayla korunuyor.", "This PDF is protected by a password."))
        pages = [(page.extract_text() or "").strip() for page in reader.pages[:MAX_PAGES]]
    except (PyPdfError, ValueError, KeyError, TypeError, RecursionError) as exc:
        if isinstance(exc, DocumentError):
            raise
        raise DocumentError(text("PDF okunamadı, bozuk olabilir.", "The PDF is damaged or unreadable.")) from exc
    label = text("Sayfa", "Page")
    return "\n\n".join(f"[{label} {number}]\n{page}" for number, page in enumerate(pages, start=1) if page)


def _xml(archive: zipfile.ZipFile, name: str) -> ET.Element:
    raw = archive.read(name)
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise DocumentError(text("Belge güvenli olmayan içerik taşıyor.", "The document has unsafe content."))
    return ET.fromstring(raw)  # noqa: S314 - DTD and entity declarations were rejected above


def _local(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _paragraphs(root: ET.Element) -> list[str]:
    lines = []
    for paragraph in root.iter():
        if _local(paragraph) != "p":
            continue
        parts = []
        for node in paragraph.iter():
            kind = _local(node)
            if kind == "t":
                parts.append(node.text or "")
            elif kind in {"tab", "br"}:
                parts.append(" ")
        lines.append("".join(parts).strip())
    return [line for line in lines if line]


def _word(archive: zipfile.ZipFile) -> str:
    return "\n".join(_paragraphs(_xml(archive, "word/document.xml")))


def _number(name: str) -> int:
    return int(re.sub(r"\D", "", Path(name).stem) or 0)


def _slides(archive: zipfile.ZipFile) -> str:
    names = sorted((n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=_number)
    label = text("Slayt", "Slide")
    return "\n\n".join(
        f"[{label} {number}]\n" + "\n".join(_paragraphs(_xml(archive, name)))
        for number, name in enumerate(names, start=1)
    )


def _sheets(archive: zipfile.ZipFile) -> str:
    shared: list[str] = []
    if "xl/sharedStrings.xml" in archive.namelist():
        for item in _xml(archive, "xl/sharedStrings.xml"):
            shared.append("".join(node.text or "" for node in item.iter() if _local(node) == "t"))
    names = sorted((n for n in archive.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)), key=_number)
    sheets = []
    for number, name in enumerate(names, start=1):
        rows = []
        for row in (node for node in _xml(archive, name).iter() if _local(node) == "row"):
            cells = []
            for cell in row:
                value = next((node.text or "" for node in cell.iter() if _local(node) in {"v", "t"}), "")
                if cell.get("t") == "s" and value.isdigit() and int(value) < len(shared):
                    value = shared[int(value)]
                cells.append(value)
            if any(cells):
                rows.append("\t".join(cells))
        sheets.append(f"[{text('Sayfa', 'Sheet')} {number}]\n" + "\n".join(rows))
    return "\n\n".join(sheets)


def _office(path: Path, read: Callable[[zipfile.ZipFile], str]) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED_BYTES:
                raise DocumentError(text("Belge çok büyük.", "The document is too large."))
            return read(archive)
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise DocumentError(text("Belge okunamadı, bozuk olabilir.", "The document is damaged or unreadable.")) from exc


class _Html(HTMLParser):
    _BLOCKS = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"})
    _HIDDEN = frozenset({"script", "style", "noscript", "template"})

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._hidden += tag in self._HIDDEN
        if tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        self._hidden = max(0, self._hidden - (tag in self._HIDDEN))

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data)


def _html(path: Path) -> str:
    parser = _Html()
    parser.feed(_decode(path.read_bytes()))
    return "".join(parser.parts)


def supported(path: Path) -> bool:
    return path.suffix.casefold() in PLAIN | IMAGES | {".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm"}


def read_document(path: Path) -> str:
    """Return the text of a file; pictures are handled by the caller."""
    suffix = path.suffix.casefold()
    if not path.is_file():
        raise DocumentError(text("Dosya bulunamadı.", "The file was not found."))
    if not supported(path):
        raise DocumentError(
            text(
                f"{suffix or path.name} dosyaları desteklenmiyor. PDF, Word, Excel, PowerPoint, metin veya resim ekle.",
                f"{suffix or path.name} files are not supported. Add a PDF, Word, Excel, PowerPoint, text or picture.",
            )
        )
    if path.stat().st_size > MAX_FILE_BYTES:
        raise DocumentError(text("Dosya 50 MB'tan büyük.", "The file is larger than 50 MB."))
    readers: dict[str, Callable[[], str]] = {
        ".pdf": lambda: _pdf(path),
        ".docx": lambda: _office(path, _word),
        ".pptx": lambda: _office(path, _slides),
        ".xlsx": lambda: _office(path, _sheets),
        ".html": lambda: _html(path),
        ".htm": lambda: _html(path),
    }
    try:
        content = readers.get(suffix, lambda: _decode(path.read_bytes()))()
    except OSError as exc:
        raise DocumentError(text("Dosya açılamadı.", "The file could not be opened.")) from exc
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", content.replace("\r\n", "\n"))).strip()
