"""The focus timer, asking saved words again, and how Hoolo talks."""

from __future__ import annotations

import asyncio
import datetime as dt
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest

from actions import focus as focus_tool
from actions import words as word_tools
from api.handlers import setup
from config.settings import GENERAL_PREFERENCES, Settings
from core import focus as focus_module
from core.bus import EventBus
from core.context_builder import STYLES, ContextBuilder
from core.focus import FocusTimer
from memory import db, words

TODAY = dt.date(2026, 12, 26)


# ── Focus ─────────────────────────────────────────────────────────────────


def heard(events: EventBus) -> list[tuple[str, str, int]]:
    found: list[tuple[str, str, int]] = []
    events.on("focus.changed", lambda focus, change: found.append((change, focus["phase"], focus["round"])))
    return found


def test_rounds_and_breaks_follow_each_other(monkeypatch: pytest.MonkeyPatch) -> None:
    events = EventBus()
    seen = heard(events)
    # Every look at the clock is twenty minutes later.
    clock = [dt.datetime(2026, 12, 26, 9, 0, tzinfo=dt.UTC)]

    def later() -> dt.datetime:
        clock[0] += dt.timedelta(minutes=20)
        return clock[0]

    monkeypatch.setattr(focus_module, "_now", later)
    timer = FocusTimer(events, look_every=0.001)
    timer.start(25, 5, 2, "  Rapor   yaz ")
    deadline = time.monotonic() + 5
    while len(seen) < 4 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert seen == [("started", "focus", 1), ("break", "break", 1), ("resumed", "focus", 2), ("finished", "idle", 2)]
    assert timer.focus.goal == "Rapor yaz" and timer.focus.ends_at is None


def test_a_new_start_replaces_the_old_one_and_stop_ends_it() -> None:
    events = EventBus()
    seen = heard(events)
    timer = FocusTimer(events, look_every=0.01)
    timer.stop()
    assert seen == []
    timer.start(25)
    timer.start(50, 10, 3)
    ends = dt.datetime.fromisoformat(timer.focus.ends_at or "")
    assert dt.timedelta(minutes=49) < ends - dt.datetime.now(dt.UTC) <= dt.timedelta(minutes=50)
    timer.stop()
    assert [name for name, *_rest in seen] == ["started", "started", "stopped"]
    for wrong in ({"minutes": 0}, {"minutes": 500}, {"break_minutes": 0}, {"rounds": 99}):
        with pytest.raises(ValueError):
            timer.start(**wrong)


def test_the_timer_can_be_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    timer = FocusTimer(EventBus(), look_every=0.01)
    monkeypatch.setattr(focus_tool, "timer", timer)

    def say(**wish: Any) -> str:
        return asyncio.run(focus_tool.focus_mode(**wish))

    assert "yok" in say(action="status")
    assert "50 dakikalık" in say(minutes=50, rounds=2)
    assert "50 dakika kaldı (1/2. tur)" in say(action="status")
    assert say(minutes=900).startswith("Hata:") and say(action="pause").startswith("Hata:")
    assert "bitirildi" in say(action="stop") and "yok" in say(action="stop")


# ── Asking words again ────────────────────────────────────────────────────


def test_a_known_word_is_asked_later_and_later(isolated_db: Path) -> None:
    word = words.save_word("rain", "yağmur", language="en")[0]
    assert word["stage"] == 0 and word["due_on"] == (dt.date.today() + dt.timedelta(days=1)).isoformat()
    day, waited = dt.date.fromisoformat(word["due_on"]), []
    while word["due_on"]:
        assert [item["id"] for item in words.due_words(day)] == [word["id"]]
        word = words.review_word(word["id"], known=True, today=day) or {}
        if word["due_on"]:
            waited.append((dt.date.fromisoformat(word["due_on"]) - day).days)
            day = dt.date.fromisoformat(word["due_on"])
    assert waited == [3, 7, 14, 30] and word["stage"] == 5
    assert words.due_words(day + dt.timedelta(days=999)) == []

    # Looked up again: it was not known after all.
    again = words.save_word("Rain", language="en")[0]
    assert again["stage"] == 0 and again["due_on"]


def test_forgotten_early_and_empty_words(isolated_db: Path) -> None:
    word = words.save_word("snow", "kar", language="en")[0]
    words.save_word("no meaning")
    due = dt.date.fromisoformat(word["due_on"])
    words.review_word(word["id"], known=True, today=due)
    early = words.review_word(word["id"], known=True, today=due) or {}
    assert early["stage"] == 1  # A second time on the same day changes nothing.
    forgotten = words.review_word(word["id"], known=False, today=due) or {}
    assert forgotten["stage"] == 0 and forgotten["due_on"] == (due + dt.timedelta(days=1)).isoformat()
    assert [item["term"] for item in words.due_words(due + dt.timedelta(days=9))] == ["snow"]
    assert words.review_word(999, known=True) is None


def test_the_review_can_be_done_by_talking(isolated_db: Path) -> None:
    word = words.save_word("rain", "yağmur", language="en")[0]
    assert "yok" in asyncio.run(word_tools.find_words(due=True))
    connection = db.get_db()
    connection.execute("UPDATE words SET due_on = '2026-01-01'")
    connection.commit()
    assert "rain: yağmur" in asyncio.run(word_tools.find_words(due=True))
    assert "Yeniden sorulacağı gün" in asyncio.run(word_tools.record_word_review("RAIN", known=True))
    assert (words.get_word(word["id"]) or {})["stage"] == 1
    assert asyncio.run(word_tools.record_word_review("sun", known=True)).startswith("Hata:")


def test_words_saved_before_this_version_are_asked_today(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    connection = sqlite3.connect(tmp_path / "old.db")
    monkeypatch.setattr(db, "MIGRATIONS", db.MIGRATIONS[:12])
    db._apply_migrations(connection)
    connection.execute(
        "INSERT INTO words(term, term_key, meaning, created_at, updated_at) VALUES ('rain', 'rain', 'yağmur', 'x', 'x')"
    )
    connection.commit()
    monkeypatch.undo()
    db._apply_migrations(connection)
    assert connection.execute("SELECT stage, due_on FROM words").fetchall() == [(0, dt.date.today().isoformat())]
    connection.close()


# ── How Hoolo talks ───────────────────────────────────────────────────────


def test_every_general_setting_can_be_changed_and_read_back() -> None:
    known = set(GENERAL_PREFERENCES)
    assert set(setup.GeneralUpdate.model_fields) - {"request_id"} == known
    # The path of the Google file is shown under another name.
    assert set(setup.general_payload(Settings())) - {"google_client_file"} == known - {"google_calendar_creds"}


def test_the_chosen_style_is_part_of_every_conversation(isolated_db: Path) -> None:
    for style, words_of_it in STYLES.items():
        assert ContextBuilder(style=style).build_system_prompt().count(words_of_it) == 1
    assert STYLES["friendly"] in ContextBuilder(style="rude").build_system_prompt()
    assert Settings(speaking_style="rude").speaking_style == "friendly"
    assert set(STYLES) == {"friendly", "formal", "playful"}
