"""Finding, showing, moving, renaming and tidying the user's files."""

from __future__ import annotations

import asyncio
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from actions import tool
from core.messages import text
from desktop import DesktopError, changes, files


async def _attempt(function: Callable[..., str], *args: Any) -> str:
    try:
        return await asyncio.to_thread(function, *args)
    except (DesktopError, OSError, ValueError) as exc:
        return f"Hata: {exc}"


def _show_in_explorer(path_value: str) -> str:
    path = files.check_personal(Path(path_value).expanduser())
    if not path.exists():
        return "Hata: Dosya veya klasör bulunamadı."
    command = ["explorer.exe", str(path)] if path.is_dir() else ["explorer.exe", f"/select,{path}"]
    subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return f"Dosya Gezgini'nde gösterildi: {path.name}"


@tool(
    description="Kişisel bir klasörü açar veya dosyayı Dosya Gezgini'nde seçer. Dosyayı çalıştırmaz ve değiştirmez.",
    parameters={"path": {"type": "STRING", "description": "Mevcut dosya veya klasörün tam yolu"}},
    risk="open",
)
async def show_in_file_explorer(path: str) -> str:
    return await _attempt(_show_in_explorer, path)


def _search(query: str, folder: str, extensions: list[str], days: int) -> str:
    found = files.search(query, folder, extensions=extensions, modified_within_days=max(0, days))
    if not found:
        return "Eşleşen dosya bulunamadı."
    return "\n".join(f"- {item['path']} ({item['modified']}, {item['size'] // 1024} KB)" for item in found)


@tool(
    description="Kişisel klasörlerde dosya ve klasörleri adına, türüne veya tarihine göre arar. İçeriklerini okumaz.",
    parameters={
        "query": {"type": "STRING", "description": "Addaki kelimeler; yalnızca tür veya tarih için boş olabilir"},
        "folder": {"type": "STRING", "description": "İndirilenler, Masaüstü, Belgeler gibi bir ad veya tam yol"},
        "extensions": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Örn. pdf, docx"},
        "modified_within_days": {"type": "INTEGER", "description": "Son kaç günde değişenler; 0 hepsi"},
    },
    risk="read",
    timeout_seconds=20,
)
async def search_files(
    query: str = "", folder: str = "", extensions: list[str] | None = None, modified_within_days: int = 0
) -> str:
    return await _attempt(_search, query, folder, extensions or [], int(modified_within_days))


def _preview(moves: list[files.Move]) -> str:
    lines = [f"• {Path(move.source).name} → {Path(move.target).name}" for move in moves[:6]]
    if len(moves) > 6:
        lines.append(text(f"… ve {len(moves) - 6} dosya daha", f"… and {len(moves) - 6} more"))
    return "\n".join(lines)


def _summary(args: dict[str, Any]) -> str:
    """Show what would really happen, so the approval is an informed one."""
    action, folder = str(args.get("action")), str(args.get("folder", ""))
    undo_note = text("Geri alınabilir.", "This can be undone.")
    try:
        if action == "tidy":
            moves = files.plan_tidy(folder, by=str(args.get("by") or "type"))
            groups = sorted({Path(move.target).parent.name for move in moves})
            return text(
                f"{folder}: {len(moves)} dosya şu klasörlere ayrılacak: {', '.join(groups) or '-'}. {undo_note}",
                f"{folder}: {len(moves)} files will be sorted into: {', '.join(groups) or '-'}. {undo_note}",
            )
        if action == "rename":
            moves = files.plan_rename(
                folder,
                str(args.get("pattern", "")),
                find=str(args.get("find") or ""),
                extensions=args.get("extensions") or [],
            )
            count = len(moves)
            head = text(f"{count} dosya yeniden adlandırılacak. {undo_note}", f"Rename {count} files. {undo_note}")
            return f"{head}\n{_preview(moves)}"
        paths = [Path(str(item)).name for item in args.get("paths") or []]
        names = ", ".join(paths[:6]) + (f" (+{len(paths) - 6})" if len(paths) > 6 else "")
        if action == "move":
            return text(
                f"{folder} klasörüne taşınacak: {names}. {undo_note}", f"Move to {folder}: {names}. {undo_note}"
            )
        if action == "delete":
            return text(f"Geri dönüşüm kutusuna gönderilecek: {names}", f"Send to the recycle bin: {names}")
    except (DesktopError, OSError) as exc:
        return str(exc)
    return text("Son dosya işlemi geri alınacak.", "Undo the last file change.")


def _change(args: dict[str, Any]) -> str:
    action = args["action"]
    if action == "move":
        return changes.move(args["paths"], args["folder"])
    if action == "rename":
        return changes.rename(args["folder"], args["pattern"], args["find"], args["extensions"])
    if action == "tidy":
        return changes.tidy(args["folder"], args["by"])
    if action == "undo":
        return changes.undo()
    if action == "delete":
        return f"{len(files.recycle(args['paths']))} öğe geri dönüşüm kutusuna gönderildi."
    return "Hata: Geçersiz dosya işlemi."


@tool(
    description=(
        "Kişisel dosyaları taşır, toplu yeniden adlandırır, bir klasörü türe veya aya göre düzenler, geri dönüşüm "
        "kutusuna gönderir ya da son dosya işlemini geri alır. Hiçbir dosyanın üzerine yazmaz. Tam yolları "
        "search_files ile bul."
    ),
    parameters={
        "action": {"type": "STRING", "enum": ["move", "rename", "tidy", "delete", "undo"]},
        "paths": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "move ve delete için tam yollar"},
        "folder": {"type": "STRING", "description": "Hedef klasör veya düzenlenecek klasör (örn. İndirilenler)"},
        "by": {"type": "STRING", "enum": ["type", "month"], "description": "tidy ölçütü"},
        "pattern": {
            "type": "STRING",
            "description": "rename için yeni ad; {ad} eski ad, {no} sıra, {tarih} gün. find varsa onun yerine geçer",
        },
        "find": {"type": "STRING", "description": "rename için adın yalnızca değişecek parçası"},
        "extensions": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "rename için yalnızca bu türler"},
    },
    risk=lambda args: "delete" if str(args.get("action")) == "delete" else "write",
    declared_risks=["write", "delete"],
    approval_summary=_summary,
    timeout_seconds=120,
)
async def organize_files(
    action: str,
    paths: list[str] | None = None,
    folder: str = "",
    by: str = "type",
    pattern: str = "",
    find: str = "",
    extensions: list[str] | None = None,
) -> str:
    args = {
        "action": action,
        "paths": paths or [],
        "folder": folder,
        "by": by,
        "pattern": pattern,
        "find": find,
        "extensions": extensions or [],
    }
    return await _attempt(_change, args)
