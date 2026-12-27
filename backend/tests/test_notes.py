from __future__ import annotations

import asyncio
import datetime as dt
from pathlib import Path

import pytest

from actions.notes import add_note, complete_todo, find_notes
from memory import notes


def test_notes_are_sorted_searched_and_changed(isolated_db: Path) -> None:
    today = dt.date.today()
    later = notes.create_note("Sonra", kind="todo", due_on=(today + dt.timedelta(days=3)).isoformat())
    notes.create_note("Bugün", kind="todo", due_on=today.isoformat())
    notes.create_note("", "İlk satır başlık olur\nayrıntı")
    assert [item["title"] for item in notes.due_todos()] == ["Bugün"]
    assert notes.list_notes(query="ayrıntı")[0]["title"] == "İlk satır başlık olur"
    changed = notes.update_note(later["id"], done=True, due_on="")
    assert changed is not None and changed["done"] and changed["due_on"] is None
    assert notes.list_notes(kind="todo")[-1]["id"] == later["id"]
    assert notes.update_note(999, title="x") is None
    for bad in ({"title": "  "}, {"title": "x", "due_on": "yarın"}):
        with pytest.raises(ValueError):
            notes.create_note(**bad)


def test_the_assistant_completes_only_an_unambiguous_todo(isolated_db: Path) -> None:
    asyncio.run(add_note("Süt al", "todo"))
    asyncio.run(add_note("Süt ürünleri listesi", "todo"))
    assert "Birden fazla" in asyncio.run(complete_todo("süt"))
    assert "Bitti" in asyncio.run(complete_todo("süt al"))
    assert "Süt al" not in asyncio.run(find_notes(kind="todo"))
