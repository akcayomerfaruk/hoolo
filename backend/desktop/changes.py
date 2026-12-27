"""File changes that can be undone: plan, move, remember."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from core.messages import text
from desktop import DesktopError, files
from memory import desktop_state


def _summary(done: list[files.Move], failed: list[str], verb_tr: str, verb_en: str) -> str:
    if not done and not failed:
        return text("Değiştirilecek dosya yok.", "There is nothing to change.")
    result = text(f"{len(done)} dosya {verb_tr}.", f"{verb_en} {len(done)} files.")
    if failed:
        names = ", ".join(failed[:5])
        result += text(f" {len(failed)} dosya değiştirilemedi: {names}.", f" {len(failed)} failed: {names}.")
    return result


def run(kind: str, title: str, moves: list[files.Move]) -> tuple[list[files.Move], list[str]]:
    if not moves:
        return [], []
    operation = desktop_state.start_file_operation(kind, title)
    return files.move_all(moves, lambda move: desktop_state.record_move(operation, move.source, move.target))


def tidy(folder: str, by: str = "type") -> str:
    moves = files.plan_tidy(folder, by=by)
    title = text(f"{Path(folder).name or folder} düzenlendi", f"Tidied {Path(folder).name or folder}")
    return _summary(*run("tidy", title, moves), "düzenlendi", "Tidied")


def move(paths: Iterable[str], folder: str) -> str:
    moves = files.plan_move(paths, folder)
    return _summary(*run("move", text(f"{folder} klasörüne taşındı", f"Moved to {folder}"), moves), "taşındı", "Moved")


def rename(folder: str, pattern: str, find: str = "", extensions: Iterable[str] = ()) -> str:
    moves = files.plan_rename(folder, pattern, find=find, extensions=extensions)
    title = text(f"{folder} içinde yeniden adlandırıldı", f"Renamed in {folder}")
    return _summary(*run("rename", title, moves), "yeniden adlandırıldı", "Renamed")


def undo(operation_id: int | None = None) -> str:
    saved = desktop_state.file_moves(operation_id)
    if saved is None:
        raise DesktopError(text("Geri alınacak dosya işlemi yok.", "There is no file change to undo."))
    identifier, moves = saved
    restored, failed = files.undo(files.Move(source, target) for source, target in moves)
    if restored or not failed:
        desktop_state.mark_undone(identifier)
    result = text(f"{restored} dosya eski yerine döndü.", f"Put {restored} files back.")
    if failed:
        names = ", ".join(failed[:5])
        result += text(f" {len(failed)} dosya geri alınamadı: {names}.", f" {len(failed)} failed: {names}.")
    return result
