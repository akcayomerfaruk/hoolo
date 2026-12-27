"""Notes and to-dos the user dictates or asks about."""

from __future__ import annotations

import asyncio
from typing import Any

from actions import tool
from core.bus import bus
from core.folding import fold
from memory import notes


@tool(
    description=(
        "Kullanıcı istediğinde not veya yapılacak iş ekler. Belirli bir saatte uyarı isteniyorsa bunu değil, "
        "zamanlanmış hatırlatıcıyı kullan."
    ),
    parameters={
        "kind": {"type": "STRING", "enum": ["note", "todo"]},
        "title": {"type": "STRING", "description": "Kısa başlık veya yapılacak iş"},
        "content": {"type": "STRING", "description": "Notun ayrıntısı (isteğe bağlı)"},
        "due_on": {"type": "STRING", "description": "Yapılacak iş için gün, örn. 2026-08-09"},
    },
    risk="open",
)
async def add_note(title: str, kind: notes.NoteKind = "note", content: str = "", due_on: str = "") -> str:
    if kind not in {"note", "todo"}:
        return "Hata: kind note veya todo olmalı."
    try:
        saved = await asyncio.to_thread(notes.create_note, title, content, kind=kind, due_on=due_on or None)
    except ValueError as exc:
        return f"Hata: {exc}"
    bus.emit("notes.changed", note_id=saved["id"])
    return f"{'Yapılacaklara' if kind == 'todo' else 'Notlara'} eklendi: {saved['title']}"


def _line(item: dict[str, Any]) -> str:
    mark = ("[x] " if item["done"] else "[ ] ") if item["kind"] == "todo" else ""
    due = f" (gün: {item['due_on']})" if item["due_on"] else ""
    content = f": {item['content'][:500]}" if item["content"] and item["content"] != item["title"] else ""
    return f"- {mark}{item['title']}{due}{content}"


@tool(
    description="Kullanıcının notlarını ve yapılacaklarını listeler veya içinde arar.",
    parameters={
        "query": {"type": "STRING", "description": "Aranacak ifade; hepsi için boş"},
        "kind": {"type": "STRING", "enum": ["note", "todo", "all"]},
        "include_done": {"type": "BOOLEAN", "description": "Bitmiş işler de istenirse true"},
    },
    risk="read",
)
async def find_notes(query: str = "", kind: str = "all", include_done: bool = False) -> str:
    selected: notes.NoteKind | None = "note" if kind == "note" else "todo" if kind == "todo" else None
    found = await asyncio.to_thread(notes.list_notes, kind=selected, query=query, include_done=include_done)
    return "\n".join(_line(item) for item in found[:50]) or "Eşleşen not veya iş yok."


@tool(
    description="Bir yapılacak işi bitti olarak işaretler.",
    parameters={"title": {"type": "STRING", "description": "İşin adı veya ayırt edici bir parçası"}},
    risk="open",
)
async def complete_todo(title: str) -> str:
    open_items = await asyncio.to_thread(notes.list_notes, kind="todo", query=title, include_done=False)
    exact = [item for item in open_items if fold(item["title"]) == fold(title).strip()]
    matches = exact or open_items
    if not title.strip() or not matches:
        return "Hata: Eşleşen açık bir iş bulunamadı."
    if len(matches) > 1:
        return "Birden fazla iş eşleşti, kullanıcıya sor: " + ", ".join(item["title"] for item in matches[:8])
    await asyncio.to_thread(notes.update_note, matches[0]["id"], done=True)
    bus.emit("notes.changed", note_id=matches[0]["id"])
    return f"Bitti olarak işaretlendi: {matches[0]['title']}"
