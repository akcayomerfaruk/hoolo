"""Finds, moves, renames and tidies the user's own files, with a way back.

Only personal folders are touched, never programs or hidden data. Nothing is
overwritten, deleting means the recycle bin, and every change can be undone.
"""

from __future__ import annotations

import ctypes
import datetime as dt
import os
import re
import shutil
import time
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.folding import fold, normalize
from core.messages import text
from desktop import DesktopError

SEARCH_SECONDS = 8.0
MAX_BATCH = 500
SKIPPED_FOLDERS = {"appdata", "node_modules", ".git", ".venv", "venv", "__pycache__", "$recycle.bin"}
CATEGORIES: dict[str, tuple[str, ...]] = {
    "Belgeler": (".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".epub"),
    "Tablolar": (".xls", ".xlsx", ".csv", ".ods"),
    "Sunumlar": (".ppt", ".pptx", ".odp", ".key"),
    "Resimler": (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".heic", ".tif", ".tiff"),
    "Videolar": (".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv"),
    "Müzik": (".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"),
    "Arşivler": (".zip", ".rar", ".7z", ".tar", ".gz", ".iso"),
    "Kurulumlar": (".exe", ".msi", ".msix", ".appx"),
    "Kod": (".py", ".js", ".ts", ".html", ".css", ".json", ".java", ".c", ".cpp", ".cs", ".sql", ".ipynb"),
}
# A file the browser is still writing must stay where it is.
UNFINISHED = {".crdownload", ".part", ".partial", ".tmp", ".download", ".opdownload"}
KNOWN_FOLDERS = {
    "downloads": ("Downloads", "{374DE290-123F-4565-9164-39C4925E467B}"),
    "desktop": ("Desktop", "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"),
    "documents": ("Documents", "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"),
    "pictures": ("Pictures", "{33E28130-4E1E-4676-835A-98395C3BC3BB}"),
    "music": ("Music", "{4BD8D571-6D19-48D3-BE97-422220080E43}"),
    "videos": ("Videos", "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}"),
}
_FOLDER_NAMES = {
    "indirilenler": "downloads",
    "indirmeler": "downloads",
    "masaustu": "desktop",
    "belgeler": "documents",
    "belgelerim": "documents",
    "resimler": "pictures",
    "fotograflar": "pictures",
    "muzik": "music",
    "videolar": "videos",
}


@dataclass(frozen=True)
class Move:
    source: str
    target: str


def profile_folder() -> Path:
    return Path(os.environ.get("USERPROFILE", str(Path.home()))).absolute()


def known_folder(name: str) -> Path:
    """Ask Windows, because these folders can live in OneDrive or on another disk."""
    default, identifier = KNOWN_FOLDERS[name]
    pointer = ctypes.c_wchar_p()
    guid = (ctypes.c_byte * 16)()
    ctypes.WinDLL("ole32").CLSIDFromString(ctypes.c_wchar_p(identifier), guid)
    shell32 = ctypes.WinDLL("shell32")
    if shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(pointer)) != 0 or not pointer.value:
        return profile_folder() / default
    path = Path(pointer.value)
    ctypes.WinDLL("ole32").CoTaskMemFree(pointer)
    return path


def personal_roots() -> list[Path]:
    return [profile_folder(), *(known_folder(name) for name in KNOWN_FOLDERS)]


def resolve_folder(value: str) -> Path:
    name = normalize(value)
    known = _FOLDER_NAMES.get(name, name)
    path = known_folder(known) if known in KNOWN_FOLDERS else Path(value).expanduser()
    checked = check_personal(path)
    if not checked.is_dir():
        raise DesktopError(text(f"Klasör bulunamadı: {value}", f"Folder not found: {value}"))
    return checked


def check_personal(path: Path, roots: Iterable[Path] | None = None) -> Path:
    """Refuse anything outside personal folders, hidden data and links that lead elsewhere."""
    if not path.is_absolute():
        raise DesktopError(text("Tam dosya yolu gerekli.", "The full file path is needed."))
    try:
        resolved = path.resolve()
        allowed = [root.resolve() for root in (roots or personal_roots())]
    except OSError as exc:
        raise DesktopError(text("Dosya yolu okunamadı.", "The file path could not be read.")) from exc
    root = next((item for item in allowed if resolved.is_relative_to(item)), None)
    if root is None:
        raise DesktopError(
            text(
                "Yalnızca kişisel klasörlerindeki dosyalar üzerinde çalışabilirim.",
                "I can only work on files in your personal folders.",
            )
        )
    parts = [part.casefold() for part in resolved.relative_to(root).parts]
    if any(part in SKIPPED_FOLDERS or part.startswith(".") for part in parts):
        raise DesktopError(
            text(
                "Uygulama verileri ve gizli klasörler değiştirilemez.", "App data and hidden folders cannot be changed."
            )
        )
    return resolved


def _walk(root: Path, deadline: float) -> Iterator[os.DirEntry[str]]:
    pending = deque([root])
    while pending and time.monotonic() < deadline:
        folder = pending.popleft()  # Shallow folders first: that is where people keep things.
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name.startswith((".", "~$")) or entry.name.casefold() in SKIPPED_FOLDERS:
                        continue
                    if entry.is_symlink() or entry.is_junction():
                        continue
                    yield entry
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
        except OSError:
            continue


def search(
    query: str,
    folder: str = "",
    *,
    extensions: Iterable[str] = (),
    modified_within_days: int = 0,
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Every word must appear in the name; the newest files come first."""
    words = fold(query).split()
    wanted = {f".{item.casefold().lstrip('.')}" for item in extensions if item.strip()}
    if not words and not wanted and not modified_within_days:
        raise DesktopError(text("Aranacak dosya adı veya türü gerekli.", "A file name or type to look for is needed."))
    root = resolve_folder(folder) if folder.strip() else profile_folder()
    oldest = time.time() - modified_within_days * 86_400 if modified_within_days else 0
    found = []
    for entry in _walk(root, time.monotonic() + SEARCH_SECONDS):
        name = fold(entry.name)
        if not all(word in name for word in words) or (wanted and Path(name).suffix not in wanted):
            continue
        try:
            details = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if details.st_mtime < oldest:
            continue
        found.append(
            {
                "name": entry.name,
                "path": entry.path,
                "folder": entry.is_dir(follow_symlinks=False),
                "size": details.st_size,
                "modified": dt.datetime.fromtimestamp(details.st_mtime).isoformat(timespec="minutes"),
            }
        )
    return sorted(found, key=lambda item: str(item["modified"]), reverse=True)[: max(1, min(limit, 200))]


def free_name(target: Path) -> Path:
    """`rapor.pdf` becomes `rapor (2).pdf` instead of replacing an existing file."""
    if not target.exists():
        return target
    for number in range(2, 1000):
        candidate = target.with_name(f"{target.stem} ({number}){target.suffix}")
        if not candidate.exists():
            return candidate
    raise DesktopError(
        text(
            f"Aynı adda çok fazla dosya var: {target.name}",
            f"There are too many files with the same name: {target.name}",
        )
    )


def move_all(moves: Iterable[Move], record: Callable[[Move], None] | None = None) -> tuple[list[Move], list[str]]:
    """Move one by one; report each success at once so a crash cannot lose the way back."""
    done, failed = [], []
    for move in moves:
        source, target = Path(move.source), Path(move.target)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            final = free_name(target)
            shutil.move(str(source), str(final))
        except (OSError, DesktopError):
            failed.append(source.name)
            continue
        completed = Move(str(source), str(final))
        done.append(completed)
        if record is not None:
            record(completed)
    return done, failed


def _refuse_main_folders(paths: Iterable[Path]) -> None:
    """The profile, Documents, Pictures and the like stay where Windows expects them."""
    protected = {root.resolve() for root in personal_roots()}
    if any(path in protected for path in paths):
        raise DesktopError(
            text("Ana kişisel klasörler taşınamaz ve silinemez.", "Main personal folders cannot be moved or deleted.")
        )


def plan_move(paths: Iterable[str], folder: str) -> list[Move]:
    target = resolve_folder(folder)
    moves = []
    for value in paths:
        source = check_personal(Path(value))
        _refuse_main_folders([source])
        if not source.exists():
            raise DesktopError(text(f"Dosya bulunamadı: {source.name}", f"File not found: {source.name}"))
        if target == source or target.is_relative_to(source):
            raise DesktopError(text("Bir klasör kendi içine taşınamaz.", "A folder cannot be moved into itself."))
        if source.parent != target:
            moves.append(Move(str(source), str(target / source.name)))
    return _limited(moves)


def plan_tidy(folder: str, *, by: str = "type", now: dt.datetime | None = None) -> list[Move]:
    """Sort loose files into subfolders; folders and unfinished downloads stay put."""
    root = resolve_folder(folder)
    moves = []
    for item in sorted(root.iterdir()):
        suffix = item.suffix.casefold()
        if not item.is_file() or item.name.startswith((".", "~$")) or suffix in UNFINISHED | {".lnk", ".ini", ".url"}:
            continue
        if by == "month":
            changed = dt.datetime.fromtimestamp(item.stat().st_mtime)
            group = f"{changed:%Y-%m}"
        else:
            group = next((name for name, suffixes in CATEGORIES.items() if suffix in suffixes), "Diğer")
        moves.append(Move(str(item), str(root / group / item.name)))
    return _limited(moves)


_INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.IGNORECASE)


def replace_part(name: str, find: str, replacement: str) -> str:
    """Case-insensitive replacement that also matches İ/i and I/ı."""
    wanted, position, result = fold(find), 0, ""
    folded = [fold(char) for char in name]
    while position < len(name):
        end = position + 1
        while end < len(name) and len("".join(folded[position:end])) < len(wanted):
            end += 1
        if "".join(folded[position:end]) == wanted:
            result, position = result + replacement, end
        else:
            result, position = result + name[position], position + 1
    return result


def plan_rename(folder: str, pattern: str, *, find: str = "", extensions: Iterable[str] = ()) -> list[Move]:
    """Rename by a pattern: {ad} old name, {no} number, {tarih} date of the file.

    With `find`, only that part of each name is replaced by `pattern`.
    """
    root = resolve_folder(folder)
    wanted = {f".{item.casefold().lstrip('.')}" for item in extensions if item.strip()}
    files = [
        item
        for item in sorted(root.iterdir(), key=lambda path: path.name.casefold())
        if item.is_file()
        and not item.name.startswith((".", "~$"))
        and (not wanted or item.suffix.casefold() in wanted)
        and (not find or fold(find) in fold(item.stem))
    ]
    width = max(2, len(str(len(files))))
    moves = []
    for number, item in enumerate(files, start=1):
        if find:
            stem = replace_part(item.stem, find, pattern)
        else:
            changed = dt.datetime.fromtimestamp(item.stat().st_mtime)
            stem = (
                pattern.replace("{ad}", item.stem)
                .replace("{no}", str(number).zfill(width))
                .replace("{tarih}", f"{changed:%Y-%m-%d}")
            )
        stem = _INVALID_NAME.sub("", stem).strip(" .")
        if not stem or _RESERVED.match(stem):
            raise DesktopError(text("Yeni ad Windows'ta kullanılamıyor.", "Windows does not allow this name."))
        if stem != item.stem:
            moves.append(Move(str(item), str(item.with_name(stem + item.suffix))))
    if len(moves) > 1 and not find and "{no}" not in pattern and "{ad}" not in pattern:
        raise DesktopError(
            text("Birden fazla dosya için ada {no} veya {ad} ekle.", "For several files, add {no} or {ad} to the name.")
        )
    return _limited(moves)


def _limited(moves: list[Move]) -> list[Move]:
    if len(moves) > MAX_BATCH:
        raise DesktopError(
            text(
                f"Bir seferde en fazla {MAX_BATCH} dosya değiştirilebilir ({len(moves)} bulundu).",
                f"At most {MAX_BATCH} files can be changed at once ({len(moves)} found).",
            )
        )
    return moves


class _FileOperation(ctypes.Structure):
    _fields_ = (
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", ctypes.c_void_p),
        ("pTo", ctypes.c_void_p),
        ("fFlags", wintypes.WORD),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    )


def recycle(paths: Iterable[str]) -> list[str]:
    """Send files to the recycle bin; permanent deletion is not offered."""
    checked = [check_personal(Path(value)) for value in paths]
    missing = [path.name for path in checked if not path.exists()]
    if missing:
        raise DesktopError(
            text(f"Dosya bulunamadı: {', '.join(missing[:5])}", f"File not found: {', '.join(missing[:5])}")
        )
    _refuse_main_folders(checked)
    if not checked:
        return []
    names = ctypes.create_unicode_buffer("\0".join(str(path) for path in checked) + "\0")
    # Delete, allow undo, no confirmation, no error dialogs, silent. The last flag makes Windows ask
    # when something does not fit into the recycle bin and would be gone for good.
    flags = 0x0040 | 0x0010 | 0x0400 | 0x0004 | 0x4000
    operation = _FileOperation(None, 3, ctypes.cast(names, ctypes.c_void_p), None, flags, False, None, None)
    result = ctypes.WinDLL("shell32").SHFileOperationW(ctypes.byref(operation))
    if result != 0 or operation.fAnyOperationsAborted:
        raise DesktopError(
            text(
                "Dosyalar geri dönüşüm kutusuna taşınamadı. Açık bir dosya olabilir.",
                "The files could not be moved to the recycle bin. One of them may be open.",
            )
        )
    return [str(path) for path in checked]


def _is_tidy_group(name: str) -> bool:
    return name in CATEGORIES or name == "Diğer" or bool(re.fullmatch(r"\d{4}-\d{2}", name))


def undo(moves: Iterable[Move]) -> tuple[int, list[str]]:
    """Put files back in reverse order; empty folders created by a tidy are removed."""
    restored, failed, folders = 0, [], set()
    for move in reversed(list(moves)):
        current, original = Path(move.target), Path(move.source)
        try:
            check_personal(current)
            check_personal(original)
            if not current.exists() or original.exists():
                failed.append(original.name)
                continue
            original.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(current), str(original))
        except (OSError, DesktopError):
            failed.append(original.name)
            continue
        restored += 1
        if current.parent.parent == original.parent and _is_tidy_group(current.parent.name):
            folders.add(current.parent)
    for folder in folders:
        try:
            folder.rmdir()  # Fails, as intended, when anything is left inside.
        except OSError:
            continue
    return restored, failed
